**Their words:**

A few updates:
1. the CLAUDE.md section heading becomes ## Agreed rules for the whole project (kept by never-say-it-twice). Keep the markers, and make sure the hash check and restore still recognise an existing section with the old heading.
2.  the line's source reads (said by <who>, <date>) for rules from the person, (learned from a failed run, <date>) for lessons, and keeps written in <file> for human lines. Existing rules render the new way on the next render. Update the line format in CLAUDE.md, DESIGN.md and the README examples, and any scenario checks that match the old format.
3. README Extensions section, after "What it does", one line each:
/never-say-it-twice-rp:status health command;
staleness for lines people wrote;
the quote guard against prompt injection (rules only from the person's words);
failures hidden inside compound commands;
Why (inferred);
text-only Until;
section restore after git checkout;
graceful failure notices (missing python3, unwritable .claude/, internal errors);
secret scrubbing of every write.
Link each to its edge case or results file.

Commit and push. Then run ./scenarios/demo/setup.sh once

**What I did:**

- I changed the section heading in render.py and kept the markers. An old-format section is still recognised as ours in two ways: the stored hash of our last write, or, when render.json is missing, an exact match of the old heading and old source wording. Such a section is re-rendered the new way. If it was edited by hand it is still flagged, and if it was removed it is restored with the new heading.
- I added `render.source_text`. It gives "(said by <who>, <date>)" for the person's rules and "(learned from a failed run, <date>)" for lessons. Human lines keep "written in <file> (line N)". The deny and reminder `Source:` now use the same wording. Rules already kept render the new way on the next render, because the wording is applied at render time.
- I added tests for the format change (E167, 5 new) and updated the expected strings in test_render, test_clean and test_enforce. 289 tests pass.
- I updated the scenario checks: run.py (utc, replace) and long.py now accept both source formats and "Why (inferred)", and a task line whose text starts with "When".
- I updated the line format in CLAUDE.md and DESIGN.md (with an examples paragraph and the heading in Storage), the README examples, and added the README Extensions section with 9 linked lines.
- `./check`: all PASS. I committed and pushed e20200d, then ran ./scenarios/demo/setup.sh once. It rebuilt ~/sandbox/demo-invoices with 2 commits on 2 branches and a clean tree, and left this repo clean.

**Files changed:** solution/nsit/render.py, solution/nsit/enforce.py, tests/test_render.py, tests/test_clean.py, tests/test_enforce.py, scenarios/run.py, scenarios/long.py, CLAUDE.md, docs/DESIGN.md, docs/EDGE-CASES.md, README.md

**Where it stands:** Done and pushed. The demo project is ready. The overflow file `nsit-project.md` keeps its own heading, "# Agreed rules (kept by never-say-it-twice)", because only the CLAUDE.md section was asked for.
