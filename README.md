# SlashNote for Claude Code

This is a local preview of plugin v2. It needs the matching SlashNote build with the embedded CLI, macOS 15 or newer, Pro and Claude Code with plugin profile support. The local validation used Claude Code 2.1.346. Earlier marketplace releases use the legacy connection.

## Connect

1. Keep the matching signed app at `/Applications/SlashNote.app`. Turn on **Settings → MCP → Local agents**. The plugin needs no anonymous HTTP server.
2. Check `/mcp` for previous SlashNote entries. Back up your configuration and disable only the previous SlashNote registration before enabling v2. Leave unrelated servers and existing schedules alone. To try the checkout without installing it, run `claude --plugin-dir "/absolute/path/to/ClaudeCodePlugin"` from your project. Use one copy of the plugin.
3. Choose a tool profile in the plugin settings. The default is `plan`. Changing it requires a fresh MCP connection. If the CLI is missing or your client cannot load the selected profile, stop and check the installation. For another app path use the manual stdio setup in SlashNote with this plugin disabled.
4. Ask Claude to call `connection_status` on the plugin server. To connect, request pairing. Enter the six-digit code yourself in SlashNote, review the scope and select a sticker if prompted. Only approve requests you started. Check the returned session ID and rights. Claude may send permitted content to its provider.
5. A session lasts at most 30 minutes. Disconnect by ID in SlashNote or disable Local agents to close all sessions. To uninstall, stop the optional launcher and disable or remove this plugin. With a temporary plugin directory, start the next session without the flag. Keep the legacy integration disabled unless you explicitly choose to restore it. An old open bridge permits anonymous local access.

| Profile | Scope |
| --- | --- |
| create | Save a new note |
| plan | Create plans and manage their tasks and windows in this connection |
| review | Read and search one selected sticker |
| tasks | Read checklist rows and set status on one selected sticker |
| editor | Read, edit and reorder tasks on one selected sticker |
| windows | Control a selected window |

For a persistent **local** installation, use a clean, trusted package instead of the temporary flag. This adds the local directory as a marketplace and records the selected profile in Claude Code.

```sh
claude plugin marketplace add "/absolute/path/to/ClaudeCodePlugin"
claude plugin install slashnote@slashnote-app-claude-code-plugin --config profile=plan
```

To remove this installation run `claude plugin uninstall slashnote@slashnote-app-claude-code-plugin`. Remove the local marketplace only if you added it for this test and no longer use it.

## Skills

Try `/slashnote:note-todo Build, test, ship` with the plan profile. Verify the save receipt and window separately. The plugin provides eleven skills.

| Skills | Use |
| --- | --- |
| note, note-bug, note-decide, note-meeting, note-snippet | Capture a note from the requested material |
| note-standup, note-wrapup, note-context | Summarize known facts on request |
| note-todo, note-loop | Create a checklist and work through verified tasks in this session |
| note-find | Search the owner's selected note with review or editor |

Use editor for appending to an existing note. Updates require its current revision. On a conflict or uncertain result, check the saved state before proceeding. Autonomous Note Loop and scheduled terminal launches remain outside this preview. Existing schedules and old local state files are left untouched.

## Optional hooks

Normal plugin sessions do not start an HTTPS listener. The launcher needs Python 3.9+ at `/usr/bin/python3`. Run the following from the project directory with a trusted installation of Claude Code. If the plugin is installed already, omit the arguments after the script path.

```sh
plugin="/absolute/path/to/ClaudeCodePlugin"
"$plugin/scripts/with-hooks.py" -- --plugin-dir "$plugin"
```

Open the target sticker first. The launcher starts a fresh Claude session. In SlashNote approve the tasks profile for **one** open sticker using the code printed in the terminal. This permission includes reading task rows and changing status. The MCP connection still asks separately. Ending the launcher closes its access. Each session gets a new certificate and token over a private socket. The launcher keeps the token in memory. Hooks receive no token, certificate or general REST interface.

| Event | Behavior |
| --- | --- |
| SessionStart | Show completed and total counts for the selected note |
| TaskCompleted | Only an explicit binding can set a task to done. A repeat, another session or an unbound task cannot toggle a row |
| Stop | Report counts without blocking exit or completing a loop |
| PreCompact | Off by default. With `--snapshot` and separate create approval, save at most one quiet note such as “Claude Code · 2/5 tasks complete”. No transcript, branch, project name, file or task text |

To authorize a completion, pass `--bind '1=SLASHNOTE_TASK_UUID'` before `--` for Claude task ID 1 in the new session. Use the actual task UUID from a permitted `list_tasks` response or creation receipt. Repeat the flag for distinct pairs. If you do not know both IDs, omit the binding and use explicit status changes through MCP. Bindings are limited to the approved note and revision. A stale event is consumed even if the request fails. Verify progress yourself after an uncertain result.

Only use the launcher with a trusted session and project. A descendant of the launched client can submit events for that session, including previously authorized completions. An event does not prove that the work succeeded. No old project state or custom HTTP base URL is read. An invalid event or revoked grant never holds Claude open.

## Offline checks

Run `/usr/bin/python3 -B tests/test_hooks.py` and `claude plugin validate .` on a clean package. On macOS, run `/usr/bin/python3 -B tests/validate_package.py "$(command -v claude)"` to validate the Git index and rehearse install and uninstall in an offline temporary profile. The matching macOS repository has the native TLS integration fixture under Tools/NoteAudit. Do not use a personal library for tests.

[SlashNote](https://slashnote.app) · [Claude Code plugin settings](https://code.claude.com/docs/en/plugins/manifest-reference) · [Claude Code hook events](https://code.claude.com/docs/en/hooks)
