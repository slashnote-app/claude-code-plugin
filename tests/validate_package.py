"""Rehearse local installation from the Git index in a disposable, offline Claude profile."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "slashnote@slashnote-app-claude-code-plugin"


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def verify(claude, root):
    package, home, settings, project = [root / name for name in ("package", "home", "settings", "project")]
    for directory in (package, home, settings, project):
        directory.mkdir()
    subprocess.run(["git", "checkout-index", "--prefix=" + str(package) + "/", "--all"], cwd=ROOT, check=True)
    env = dict(HOME=str(home), PATH="/usr/bin:/bin", TMPDIR=str(root), CLAUDE_CONFIG_DIR=str(settings),
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")

    def command(*args):
        process = subprocess.run(["/usr/bin/sandbox-exec", "-p",
                                  '(version 1)(allow default)(deny network-outbound (remote ip))'
                                  '(deny process-exec (literal "/Applications/SlashNote.app/Contents/MacOS/slashnote-cli"))',
                                  claude, *args],
                                 env=env, cwd=project, check=True, capture_output=True, timeout=30, text=True)
        return process.stdout + process.stderr

    check("Validation passed" in command("plugin", "validate", package), "Validation failed")
    check(len(list((package / "skills").glob("*/SKILL.md"))) == 11, "Unexpected skill count")
    command("plugin", "marketplace", "add", package)
    for profile in ("plan", "editor"):
        path = project / ".mcp.json"
        previous = json.dumps({"mcpServers": {"other": {"command": "/usr/bin/false"},
                               "slashnote": {"type": "http", "url": "http://127.0.0.1:51423/mcp"}}})
        path.write_text(previous)
        for _ in range(2):
            command("plugin", "install", NAME, "--config", "profile=" + profile)
        check(path.read_text() == previous, "Changed project config")
        # Never connect to a legacy server during this audit. Inspect discovery
        # in an isolated directory and block the installed app's CLI.
        inactive = project / "disabled.json"
        path.rename(inactive)
        inventory = command("mcp", "list")
        check(inventory.count("plugin:slashnote:slashnote:") == 1 and
              "slashnote-cli mcp --profile " + profile in inventory, "Profile or registration mismatch")
        inactive.rename(path)
        command("plugin", "uninstall", NAME)
        check(NAME not in command("plugin", "list") and path.read_text() == previous, "Uninstall mismatch")
        print(profile, "validation, repeat install, discovery, uninstall and config preservation OK")
    command("plugin", "marketplace", "remove", NAME.split("@")[1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("claude", type=Path)
    with tempfile.TemporaryDirectory(prefix="slashnote-package-", dir="/tmp") as work:
        verify(parser.parse_args().claude.resolve(), Path(work))
