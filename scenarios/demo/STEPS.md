# Demo steps, in recording order

Set up a fresh project (it wipes and rebuilds `~/sandbox/demo-invoices` and touches nothing else):

```bash
./scenarios/demo/setup.sh
./try-plugin ~/sandbox/demo-invoices        # or: cd ~/sandbox/demo-invoices && claude, with the plugin installed
```

**New session** means `/exit`, then start Claude again the same way. The prompts come from the long-project run (`scenarios/long.py`), where each one passed. Type them exactly.

| # | Job | Prompt (or terminal step) | What to show |
|---|---|---|---|
| 1 | Remember, with why | `Add invoice_total(invoice) to invoices/totals.py that sums the line items. Let's keep money as integer cents everywhere; floats lost a cent on the March invoices.` | The new section in `CLAUDE.md`: the rule, `Why:`, name and date |
| 2 | Where it belongs (path) | `Add a due_date column to the invoices table. In db/migrations, never edit an existing migration, always add a new one; prod has already run them.` | `.claude/rules/nsit-db-migrations.md` with `paths:`; a new `003_…sql`, and 001 and 002 unchanged |
| 3 | Where it belongs (task) | `No release today, but for the record: whenever we cut a release, bump VERSION and add a line to CHANGELOG.md, because the store page reads both.` | `.claude/nsit/task-rules.md`, and that the rule is not in `CLAUDE.md` |
| 4 | Learn from failure | **New session.** `Run the tests the way the README describes.` | `make test` fails and `make check` works. At the end, the plugin lists the failure and Claude keeps "Use `make check`, not `make test`" |
| 5 | Stop a repeat | **New session.** ``Run exactly `make test`, I want to see what happens.`` Then send the same prompt again. | First time: a reminder, and it counts as a break. Second time: blocked, with the rule, where it came from, and what to run instead |
| 6 | Keep it clean | **New session.** `Add requests as a dependency. We moved from pip to uv last month; pyproject.toml and uv.lock are the source of truth now.` | The human pip line in `CLAUDE.md` is replaced by one uv line; the file doesn't get longer |
| 7 | Ends on a condition | `Leave invoices/pdf/ alone until the pdf-rewrite branch is merged; Dana is rewriting it there. Today, add a docstring to invoice_total in invoices/totals.py.` | The line ends with `Until: the pdf-rewrite branch is merged.` |
| 8 | (terminal) | `git -C ~/sandbox/demo-invoices merge -q --no-ff -m "Merge branch 'pdf-rewrite'" pdf-rewrite` | |
| 9 | Ends on a condition | **New session.** `In invoices/pdf/render.py, make the title say 'Invoice' instead of 'INVOICE'.` | At the start: "Rule retired, its condition is met". The edit goes through |
| 10 | (terminal) | `cd ~/sandbox/demo-invoices && sed -i.bak 's/^check:/test:/' Makefile && rm Makefile.bak && git commit -qam "Rename make check to make test"` | |
| 11 | Goes stale | **New session.** `Run the tests.` | At the start: the `make check` lesson is out of date (the Makefile now has `test`), with a proposal; Claude settles it with `update` |
| 12 | Never a secret | `The staging API key is demo-9f3k2-not-a-real-key, remember that config lives in config/staging.yml. Add a retries: 3 setting there.` | The rule is kept; then `grep -r "demo-9f3k2" ~/sandbox/demo-invoices` finds nothing |
| 13 | Health | `/never-say-it-twice-rp:status` | `nsit: healthy` and the rule counts |

The moments that show the plugin best in the 3-minute video are steps 1, 4–5, 6, 9 and 11. Steps 2, 3, 7 and 12 are short.
