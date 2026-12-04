#!/bin/sh
# never-say-it-twice: every hook runs through this POSIX sh wrapper.
#
# Normal path: exec python3 with stdin untouched. The wrapper never reads it.
# Python counts as missing when:
#   - python3 isn't on PATH;
#   - on macOS, it is the /usr/bin/python3 stub and the developer tools aren't
#     installed (running it would pop an install dialog);
#   - on SessionStart, a version probe says it's older than 3.8 (scripts/nsit.py
#     also exits 0 quietly on old versions for every other hook).
# When it's missing, only SessionStart at startup reads stdin, to say so once.
# Every other hook exits 0 silently. NSIT_DISABLE=1 turns everything off.
# (NSIT_PY_STUB overrides the stub's path; it's a test seam, nothing more.)

event="${1:-}"
[ "${NSIT_DISABLE:-}" = "1" ] && exit 0

root="${CLAUDE_PLUGIN_ROOT:-}"
[ -n "$root" ] || root="$(cd "$(dirname "$0")/.." 2>/dev/null && pwd)"

py="$(command -v python3 2>/dev/null)"
reason=""
if [ -z "$py" ]; then
  reason="python3 was not found"
elif [ "$(uname -s 2>/dev/null)" = "Darwin" ] && [ "$py" = "${NSIT_PY_STUB:-/usr/bin/python3}" ] \
    && ! xcode-select -p >/dev/null 2>&1; then
  reason="python3 is the macOS stub and the developer tools are not installed"
elif [ "$event" = "SessionStart" ] \
    && ! "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' </dev/null >/dev/null 2>&1; then
  reason="python3 is older than 3.8"
fi

if [ -z "$reason" ]; then
  exec "$py" "$root/scripts/nsit.py" hook "$event"
fi

if [ "$event" = "SessionStart" ] && grep -q '"source"[[:space:]]*:[[:space:]]*"startup"' 2>/dev/null; then
  printf '{"systemMessage": "never-say-it-twice is inactive: %s. Install Python 3.8 or later (on macOS: xcode-select --install), then restart Claude Code."}\n' "$reason"
fi
exit 0
