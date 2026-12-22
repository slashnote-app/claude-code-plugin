"""Forward only event metadata. Never block Claude or send transcript data."""
import json
import os
import re
import socket
import sys


def main():
    path = os.environ.get("SLASHNOTE_EVENTS", "")
    if not re.fullmatch(r"/tmp/sn-[a-z0-9_]+/events\.sock", path):
        return
    payload = json.loads(sys.stdin.buffer.read(1048576))
    event = sys.argv[1]
    if payload.get("hook_event_name") != event:
        return
    message = {"hook_event_name": event, "session_id": payload.get("session_id")}
    if not isinstance(message["session_id"], str) or len(message["session_id"]) != 36:
        return
    if event == "TaskCompleted":
        task = payload.get("task_id")
        if not isinstance(task, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", task):
            return
        message["task_id"] = task
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(3)
        peer.connect(path)
        peer.sendall(json.dumps(message).encode() + b"\n")
        with peer.makefile("rb") as stream:
            result = json.loads(stream.readline(512))
    if event == "TaskCompleted" and result.get("skipped"):
        print("SlashNote skipped this task. No unused task binding.", file=sys.stderr)
    if event in ("SessionStart", "Stop") and "total" in result:
        done, total = result["done"], result["total"]
        if type(done) is int and type(total) is int and 0 <= done <= total:
            print(f"SlashNote · {done}/{total} tasks complete")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError, RecursionError, AttributeError):
        print("SlashNote event unavailable. Skipped.", file=sys.stderr)
