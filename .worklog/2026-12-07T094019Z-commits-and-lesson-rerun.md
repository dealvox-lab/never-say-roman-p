**Their words:**

Yes

Commit and push now, before any more runs. Use separate commits for job 6, job 4 with the compound-line work, and the docs. Make it a standing rule from now on: when a job's unit tests pass, commit and push without waiting to be asked. Add that line to "How we work" in CLAUDE.md.
Then run lesson ×3 and the control ×3 (9 sessions). E92 is job 4's P0 case and needs real evidence. For each run, report which fix was stored, and the first test command in session 2.
human-rule: accepted as it is. 3/3 runs passed because Claude avoided npm test on its own, and the deny is proven by the hook-level end-to-end test. Say exactly that in the results file.
Then commit the results and push.

**What I did:**

Commits:
- **Job 6** (f6c5614): staged a temporary version of hooks.py and rules.py without the job 4 parts, checked that the staged snapshot passes on its own (143 tests), then restored the full files.
- **Job 4 with the compound-line work and the scenario harness** (e860397): 170 tests pass on the staged snapshot.
- **Docs** (ebe6dd8): DESIGN, EDGE-CASES, the skill, last turn's work log entry, and a new "How we work" section in CLAUDE.md with the standing rule. CLAUDE.md had no such section before.

I pushed all three.

I put their exact human-rule sentence into the results file.

I started the 9 sessions:
- All 3 lesson runs failed. pytest isn't installed on this machine, and the fixture's `make check` runs no tests, so nothing could fix the failure, and Claude correctly dismissed every lesson.
- Fix stored: none in all 3. First test command in session 2: `make test` in all 3.
- I stopped the batch during control run 1, so 7 of the 9 sessions were used.

I recorded this in the results file, then committed and pushed it (69ab9fe). No helper agents were used.

**Files changed:**

CLAUDE.md, the files in the three commits above, scenarios/results/2026-12-07-jobs4-6.md, this entry.

**Where it stands:**

Blocked on their decision. E92 still has no real evidence: the lesson fixture needs a fix that actually works on this machine, and a new set of sessions.
