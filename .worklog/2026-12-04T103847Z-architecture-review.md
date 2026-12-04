**Their words:**

Of your 12 questions, 3 are sent to the team, will update.. We'll settle the rest by design. Here's the architecture I want. Your job is to find where it breaks, not to redesign it.

[pasted: their architecture: principles, storage, hooks-to-jobs mapping, redaction and conditions, about 30 lines]

Now, without writing code:

Where does this break: on an unseen project, in a headless run, in a long project of about 10 sessions?
Propose the file layout inside solution/ and the CLI interface.
Name the three riskiest assumptions, each with a cheap experiment. I already suspect two: that the skill can run nsit.py through Bash without stalling on a permission prompt in their run, and that a PreToolUse reminder (allow plus context) actually changes Claude's next move.

Keep it short. We build only after I approve.

**What I did:**

I reviewed their architecture without changing it. I listed five contradictions inside the design: a human-written line can't be replaced while the plugin "never hand-edits"; Claude can bypass the single writer by editing CLAUDE.md itself; hooks also write, so they need locking; "allow" auto-approves commands; rules have no enforce field.
I listed breaks on an unseen project, in a headless run and over about 10 sessions, including secrets in plain language and in stderr, backtick quoting, squash merges, branch-tracked memory, noisy cues and noisy failures.
I proposed a file layout and CLI commands (add via JSON on stdin, find, retire, lesson, check, render, list, hook), and three risky assumptions with experiments: the permission prompt, the reminder's effect, and whether the skill is invoked and captures rules well.
No helper agents were used. I wrote no code.

**Files changed:**

This work log entry only.

**Where it stands:**

Waiting for them to approve or adjust the design before any build. 3 of the 12 organiser questions were sent to the team; answers are pending.
