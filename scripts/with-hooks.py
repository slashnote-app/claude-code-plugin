#!/usr/bin/python3 -I
"""Start a new Claude Code session with narrowly authorized SlashNote events."""
import argparse
import base64
from contextlib import ExitStack, contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import uuid
from urllib.parse import urlencode

CLI = "/Applications/SlashNote.app/Contents/MacOS/slashnote-cli"


class AccessError(Exception):
    pass


class HTTPS:
    def __init__(self, grant):
        self.port = grant["port"]
        self.note = str(uuid.UUID(grant["noteID"])) if "noteID" in grant else None
        self.leaf = base64.b64decode(grant["certificate"], validate=True)
        self.token = grant["token"]
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.load_verify_locations(cadata=self.leaf)

    def request(self, method, path, body=None):
        # No proxy, redirects, ambient CA bundle or credential in the URL.
        conn = http.client.HTTPSConnection("127.0.0.1", self.port, context=self.context, timeout=2)
        try:
            conn.connect()
            if conn.sock.getpeercert(binary_form=True) != self.leaf:
                raise AccessError()
            headers = {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}
            conn.request(method, path, body=json.dumps(body).encode() if body else None, headers=headers)
            response = conn.getresponse()
            if response.status not in (200, 201):
                raise AccessError()
            return json.loads(response.read(1048576))
        finally:
            conn.close()


@contextmanager
def approve(profile, cli=CLI):
    parent, child = socket.socketpair()
    with parent, child:
        parent.settimeout(100)
        with subprocess.Popen([cli, "https", "--profile", profile, "--grant-fd", str(child.fileno())],
                              pass_fds=(child.fileno(),), stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL) as helper:
            child.close()
            try:
                with parent.makefile("rb") as stream:
                    line = stream.readline(8192)
                if not line.endswith(b"\n"):
                    raise AccessError()
                grant = json.loads(line)
                client = HTTPS(grant)
                if (profile == "tasks") != bool(client.note):
                    raise AccessError()
                print("SlashNote", profile, str(uuid.UUID(grant["profileID"]))[:8], file=sys.stderr)
                yield client
            finally:
                parent.close()
                try:
                    helper.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    helper.terminate()


class Events:
    """One selected note, one fresh host session. Never accept a path or text from a hook."""
    def __init__(self, run, client, bindings, snapshot=None):
        self.run = run
        self.client = client
        self.snapshot = snapshot
        self.pending = dict(bindings)
        self.path = "/notes/" + client.note + "/tasks"
        if bindings:
            missing = set(bindings.values())
            revisions = set()
            path = self.path
            seen = set()
            while missing:
                page = client.request("GET", path)
                for row in page["tasks"]:
                    task = str(uuid.UUID(row["taskId"]))
                    if task in missing and str(uuid.UUID(row["noteId"])) == client.note:
                        missing.remove(task)
                        revisions.add(row["noteRevision"])
                if missing:
                    cursor = page.get("nextCursor")
                    if not cursor or cursor in seen:
                        raise AccessError()
                    seen.add(cursor)
                    path = self.path + "?" + urlencode({"cursor": cursor})
            if len(revisions) != 1:
                raise AccessError()
            self.revision = revisions.pop()

    def handle(self, payload):
        if payload.get("session_id") != self.run:
            return {}
        event = payload["hook_event_name"]
        if event == "TaskCompleted":
            # Consume (run, Claude task ID) before I/O, even on an uncertain response.
            task = self.pending.pop(payload.get("task_id"), None)
            if task is None:
                return {"skipped": True}
            data = self.client.request("PATCH", self.path, {
                "noteRevision": self.revision, "changes": [{"taskId": task, "state": "done"}]})
            if str(uuid.UUID(data["noteId"])) != self.client.note:
                raise AccessError()
            self.revision = data["noteRevision"]
            return {"changed": data["changed"]}
        if event == "PreCompact" and self.snapshot is None:
            return {}
        if event not in ("SessionStart", "Stop", "PreCompact"):
            return {}
        stats = self.client.request("GET", "/notes/" + self.client.note + "/stats")
        done, total = stats["done"], stats["total"]
        if not (type(done) is int and type(total) is int and 0 <= done <= total):
            raise AccessError()
        if event == "PreCompact":
            target, self.snapshot = self.snapshot, None
            receipt = target.request("POST", "/notes", {
                "content": f"Claude Code · {done}/{total} tasks complete", "show": False,
                "idempotencyKey": "compact-" + self.run})
            if receipt.get("saved") is not True:
                raise AccessError()
            return {"saved": True}
        return {"done": done, "total": total}


def belongs_to_host(peer, host):
    # Darwin SOL_LOCAL / LOCAL_PEERPID. A process knowing the directory and
    # public session ID alone must not be able to submit a completion.
    pid = peer.getsockopt(0, 0x002)
    for _ in range(16):
        if pid == host.pid:
            return host.poll() is None
        if pid <= 1:
            return False
        parent = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "ppid="], capture_output=True,
                                env={"PATH": "/usr/bin:/bin"}, timeout=1)
        if parent.returncode or not parent.stdout.strip().isdigit():
            return False
        pid = int(parent.stdout)
    return False


def serve(events, root, command):
    path = str(Path(root) / "events.sock")
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(path)
        server.listen(4)
        server.settimeout(.25)
        env = dict(os.environ, SLASHNOTE_EVENTS=path)
        with subprocess.Popen(command, env=env) as host:
            while host.poll() is None:
                try:
                    peer, _ = server.accept()
                except socket.timeout:
                    continue
                with peer:
                    peer.settimeout(1)
                    try:
                        if not belongs_to_host(peer, host):
                            continue
                        with peer.makefile("rb") as stream:
                            message = json.loads(stream.readline(2048))
                        result = events.handle(message)
                        peer.sendall(json.dumps(result).encode() + b"\n")
                    except (AccessError, OSError, subprocess.TimeoutExpired, http.client.HTTPException, ValueError, TypeError,
                            AttributeError, KeyError, RecursionError):
                        print("SlashNote event skipped. Check access and the note revision.", file=sys.stderr)
            return host.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", action="append", default=[], metavar="CLAUDE_ID=TASK_UUID",
                        help="On completion mark this exact task done once in the chosen note.")
    parser.add_argument("--snapshot", action="store_true",
                        help="Separately approve creating one note at PreCompact with task counts only.")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Extra Claude arguments after --")
    options = parser.parse_args()
    bindings = {}
    for pair in options.bind:
        name, _, task = pair.partition("=")
        try:
            target = str(uuid.UUID(task))
        except ValueError:
            parser.error("Expected a SlashNote task UUID.")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", name) or name in bindings or target in bindings.values():
            parser.error("Expected unique Claude IDs and task UUIDs.")
        bindings[name] = target
    run = str(uuid.uuid4())
    args = options.args[1:] if options.args[:1] == ["--"] else options.args
    with ExitStack() as stack:
        print("Select one open note for task counts and explicitly bound completions.", file=sys.stderr)
        tasks = stack.enter_context(approve("tasks"))
        snapshot = None
        if options.snapshot:
            print("Allow one new note with completed and total counts at compaction.", file=sys.stderr)
            snapshot = stack.enter_context(approve("create"))
        events = Events(run, tasks, bindings, snapshot)
        root = stack.enter_context(tempfile.TemporaryDirectory(prefix="sn-", dir="/tmp"))
        return serve(events, root, ["claude", "--session-id", run, *args])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AccessError, OSError, http.client.HTTPException, KeyError, ValueError, TypeError):
        sys.exit("SlashNote connection failed. Check the app, approval and task bindings.")
