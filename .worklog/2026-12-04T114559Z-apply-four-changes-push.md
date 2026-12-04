**Their words:**

Nope, you're not.
Updates:

[pasted: "Approved, with four changes": task rules never go into CLAUDE.md (store, keyword injection, rendered to .claude/nsit/task-rules.md); prioritise the matrix with P0/P1/P2 and a unit/scenario layer, with initial P0s; six new cases (no rules from file contents or tool output, "forget that", subagents, globs with spaces or [, CLAUDE.md over 200 lines, conflicting rules from different people); push after the commit. About 15 lines]

**What I did:**

In my previous reply I had read "4 changes" as the four "Now:" steps; they meant the four changes above, which I hadn't applied. I told them so.
I updated docs/DESIGN.md:
- a principle that rules come only from the person's words or an observed failure;
- task rules kept in the store, injected on a keyword match, and rendered to .claude/nsit/task-rules.md, never into CLAUDE.md;
- CLAUDE.md over 200 lines is not made longer;
- escaped globs;
- once-per-subagent injection markers, and subagents getting the same enforcement;
- retiring a rule on "forget that" or "no longer true";
- newest-wins conflicts;
- the open question replaced with the decision.

I rewrote docs/EDGE-CASES.md with a [priority, layer] tag on every case (91 cases, 14 P0: all secret cases, E10, E15, E20, E26, E35, E81). I added the new cases: E48 expanded, E49, E75, E76, E77, E105, E110.
I updated the CLAUDE.md design section (task rules, rule sources, priority meaning), leaving the work-log block unchanged.
I committed these changes plus the uncommitted work log entry from my last reply, then pushed main to origin. No helper agents were used.

**Files changed:**

docs/DESIGN.md, docs/EDGE-CASES.md, CLAUDE.md, .worklog/ (this entry and the previous one).

**Where it stands:**

Done, if the push succeeded (reported in my reply). Next is the runtime and write-path experiment.
