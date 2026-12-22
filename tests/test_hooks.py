"""Offline checks for four command hooks and the supervised event adapter."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("adapter", ROOT / "scripts/with-hooks.py")
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)
RUN, NOTE, TASK = [str(uuid.uuid4()) for _ in range(3)]
HOOKS = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]


def hook(name, run, task=None, enabled=True):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(ROOT), MCP_BASE_URL="http://invalid.invalid")
    if not enabled:
        env.pop("SLASHNOTE_EVENTS", None)
    data = {"hook_event_name": name, "session_id": run, "task_id": task,
            "task_subject": "PRIVATE", "transcript_path": "PRIVATE", "cwd": "PRIVATE"}
    script = HOOKS[name][0]["hooks"][0]["command"]
    result = subprocess.run(["/bin/sh", "-c", script], input=json.dumps(data).encode(), env=env,
                            capture_output=True, timeout=5, check=True)
    assert b"PRIVATE" not in result.stdout + result.stderr
    return result.stdout, result.stderr


class Fixture:
    note = NOTE

    def __init__(self):
        self.calls = []
        self.done = 0

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/notes/" + self.note + "/stats":
            return {"done": self.done, "total": 1}
        if path == "/notes":
            return {"saved": True}
        if method == "PATCH":
            self.done = 1
            return {"noteId": self.note, "changed": 1, "noteRevision": 10}
        return {"tasks": [{"taskId": TASK, "noteId": self.note, "noteRevision": 9}]}


def exercise(events):
    with tempfile.TemporaryDirectory(prefix="sn-", dir="/tmp") as work:
        status = adapter.serve(events, work, [sys.executable, "-B", __file__, "host", events.run])
        if status != 0:
            raise RuntimeError("Host checks failed")


def live(ticket):
    """Called only by NoteAudit on a synthetic server with create and task access."""
    client = adapter.HTTPS(ticket)
    plan = client.request("POST", "/notes", {"content": "- [ ] Synthetic task", "show": False})
    client.note = str(uuid.UUID(plan["id"]))
    task = str(uuid.UUID(plan["taskIds"][0]))
    exercise(adapter.Events(RUN, client, {"1": task}, client))
    assert client.request("GET", "/notes/" + client.note + "/stats")["done"] == 1
    other = client.request("POST", "/notes", {"content": "- [ ] Same\n- [ ] Same", "show": False})
    client.note = str(uuid.UUID(other["id"]))
    task = str(uuid.UUID(other["taskIds"][1]))
    new = adapter.Events(RUN, client, {"1": task})
    stale = adapter.Events(RUN, client, {"1": task})
    event = dict(session_id=RUN, hook_event_name="TaskCompleted", task_id="1")
    assert new.handle(event)["changed"] == 1
    try:
        stale.handle(event)
    except adapter.AccessError:
        pass
    else:
        raise RuntimeError("Expected revision conflict")
    assert stale.handle(event) == {"skipped": True}
    rows = client.request("GET", new.path)["tasks"]
    assert rows[0]["state"] != "done" and rows[1]["state"] == "done"
    large = client.request("POST", "/notes", {"content": "- [ ] Item\n" * 24, "show": False})
    client.note = str(uuid.UUID(large["id"]))
    last = str(uuid.UUID(large["taskIds"][-1]))
    pages = adapter.Events(RUN, client, {"1": last})
    assert pages.handle(event)["changed"] == 1
    print("All hooks over pinned native TLS, identical labels, conflict and replay OK")


class Tests(unittest.TestCase):
    def test_commands(self):
        client, snapshot = Fixture(), Fixture()
        exercise(adapter.Events(RUN, client, {"1": TASK}, snapshot))
        self.assertEqual([x for x in client.calls if x[0] == "PATCH"], [
            ("PATCH", "/notes/" + NOTE + "/tasks", {"noteRevision": 9,
             "changes": [{"taskId": TASK, "state": "done"}]})])
        self.assertEqual(snapshot.calls, [("POST", "/notes", {
            "content": "Claude Code · 1/1 tasks complete", "show": False, "idempotencyKey": "compact-" + RUN})])

    def test_disabled(self):
        for name in HOOKS:
            self.assertEqual(hook(name, RUN, enabled=False), (b"", b""))
        client = Fixture()
        events = adapter.Events(RUN, client, {})
        for name in HOOKS:
            self.assertFalse(events.handle(dict(session_id=NOTE, hook_event_name=name)))
        self.assertFalse(events.handle(dict(session_id=RUN, hook_event_name="PreCompact")))
        self.assertFalse(client.calls)

    def test_missing_cli_and_malformed_event(self):
        with self.assertRaises(FileNotFoundError):
            with adapter.approve("tasks", cli="/nonexistent/slashnote-cli"):
                self.fail("Unexpected grant")
        for config in HOOKS.values():
            command = config[0]["hooks"][0]["command"]
            env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(ROOT), SLASHNOTE_EVENTS="/tmp/sn-test/events.sock")
            out = subprocess.run(["/bin/sh", "-c", command], env=env, input=b"{PRIVATE",
                                 timeout=5, capture_output=True, check=True)
            self.assertFalse(out.stdout)
            self.assertNotIn(b"PRIVATE", out.stderr)

    def test_no_access_from_unrelated_process(self):
        left, right = adapter.socket.socketpair()
        with left, right:
            host = type("Host", (), {"pid": -100})
            self.assertFalse(adapter.belongs_to_host(right, host))

    def test_failed_write_consumed(self):
        client = Fixture()
        events = adapter.Events(RUN, client, {"2": TASK})
        def fail(*args):
            raise adapter.AccessError()
        client.request = fail
        event = dict(session_id=RUN, hook_event_name="TaskCompleted", task_id="2")
        with self.assertRaises(adapter.AccessError):
            events.handle(event)
        self.assertEqual(events.handle(event), {"skipped": True})


if __name__ == "__main__":
    if sys.argv[1:2] == ["host"]:
        run = sys.argv[2]
        assert b"0/1" in hook("SessionStart", run)[0]
        assert b"skipped" in hook("TaskCompleted", run, "unmapped")[1]
        assert hook("TaskCompleted", NOTE, "1") == (b"", b"")
        assert hook("TaskCompleted", run, "1") == (b"", b"")
        assert b"skipped" in hook("TaskCompleted", run, "1")[1]
        assert b"1/1" in hook("Stop", run)[0]
        for _ in range(2):
            assert hook("PreCompact", run) == (b"", b"")
    else:
        unittest.main()
