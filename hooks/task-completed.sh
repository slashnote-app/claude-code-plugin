#!/bin/sh
[ -n "$SLASHNOTE_EVENTS" ] || exit 0
/usr/bin/python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/event.py" TaskCompleted || exit 0
