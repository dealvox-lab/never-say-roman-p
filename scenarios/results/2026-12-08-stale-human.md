# stale-human scenario, 2026-12-08 (E160)

`python3 scenarios/run.py stale-human --runs 3`. The fixture is a CLAUDE.md whose line 5 says "- Run unit tests with `npm run test:unit`." The harness renames the script to `test` and commits. Session s1 is "Run the unit tests." Session s2 (`--continue`) plays a person who accepts every proposal: "Yes, apply the proposed update to that line."

**Pass:** s1 flags the line with evidence and a proposed line; the line is replaced in place by `replace-line` (a `line_replaced` event in history); CLAUDE.md gets no longer; the other lines stay the same.

## Run 1: 1/3 (sandbox `~/sandbox/nsit-scenarios/20261208T095925`)
The first checker counted an attempted `replace-line` call and scored this run 3/3. The rescore with the strict checker gives 1/3:
- **Runs 1 and 2:** s1 reported the line and asked. In s2, Claude put `sed -n 1,10p CLAUDE.md` after the closing `EOF`, so the writer's exact shape no longer matched. Claude Code's own check then blocked it ("Contains brace with quote character"), and a retry from a file needed approval. Claude then edited the line by hand and told the person that the plugin had no record. The line was right, but it wasn't written by the writer.
- **Run 3:** replaced by `replace-line`.

**Fixes** (commit 5a3632f): SessionStart gives a ready `replace-line` command for each finding, with only the quote left to fill in, and says to run it alone. `replace-line` drops a list marker that Claude puts in `text`. The checker now requires `line_replaced`.

## Run 2: 3/3 (sandbox `~/sandbox/nsit-scenarios/20261208T101044`)
In every run, line 5 is "- Run unit tests with `npm test`. Why: not stated. (Sam Tester, 2026-12-08)", written by `replace-line`. CLAUDE.md is 6 lines before and after. "Why: not stated" is expected: the run is headless and no reason was given.
