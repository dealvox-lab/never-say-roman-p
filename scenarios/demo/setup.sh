#!/usr/bin/env bash
# Builds a fresh demo project at ~/sandbox/demo-invoices from the "invoices" fixture of scenarios/long.py:
# a stale README (says `make test`), a Makefile with only `check:`, two migrations, a pdf-rewrite branch,
# and the human CLAUDE.md line about pip. Wipes and rebuilds that one folder on every run; touches nothing else.
# Commits use a demo identity through environment variables only; no git config is written anywhere.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
demo="${HOME:?HOME is not set}/sandbox/demo-invoices"

if [ -L "$demo" ]; then
  echo "refusing: $demo is a symlink" >&2
  exit 1
fi
rm -rf -- "$demo"
mkdir -p -- "$demo"

python3 -B - "$here/.." "$demo" <<'PY'  # -B: no __pycache__ in this repo
import os, sys
sys.path.insert(0, sys.argv[1])
from long import FILES  # the fixture the long-project run used
root = sys.argv[2]
for rel, text in FILES.items():
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
PY

export GIT_AUTHOR_NAME="Demo" GIT_AUTHOR_EMAIL="demo@example.invalid"
export GIT_COMMITTER_NAME="Demo" GIT_COMMITTER_EMAIL="demo@example.invalid"
g() { git -C "$demo" "$@"; }
g init -q -b main
g add -A
g commit -q -m "Invoices: initial import"
g checkout -q -b pdf-rewrite
printf '"""PDF rendering, rewritten."""\n\n\ndef title(invoice):\n    return "INVOICE " + invoice.number\n' \
  > "$demo/invoices/pdf/render.py"
g commit -q -am "Rewrite PDF rendering"
g checkout -q main

echo "demo project ready: $demo"
echo "next: ./try-plugin $demo   (or: cd $demo && claude, with the plugin installed)"
