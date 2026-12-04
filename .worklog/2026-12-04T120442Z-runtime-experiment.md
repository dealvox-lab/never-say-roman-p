**Their words:**

Now, the experiment that decides the runtime and the write path. Use throwaway code in ~/sandbox/exp-runtime/, never in solution/, and run it on ~/sandbox/nsit-lab with try-plugin's flags and --plugin-dir pointed at the throwaway plugin. For the mod variant, use the built-in plugin-authoring skill and the mods docs (events, API, reference); don't guess the API.

[pasted: the candidates (P Python hooks, M mod; write paths A Bash+allow hook, B MCP tool, C mod-registered tool), the capability list to test with a canary token, the budget (about an hour, at most 20 headless runs, --max-turns 3), and the report format; about 30 lines]

**What I did:**

I loaded the plugin-authoring skill and read its reference and type declarations for session.start, prompt.context, prompt.submit, tool.call, tool.check, $.tool.register, $.process.run and $.fs. I wrote the mod into the sandbox, not the skill's dev-mods folder, so it never loaded into the build session.
I wrote two throwaway plugins in the sandbox: a Python one (command hooks, a Bash writer for A, a stdio MCP server for B) and a mod (prompt.context, prompt.submit, tool.call, tool.check and a registered tool for C). Both pass claude plugin validate.
I ran 19 headless runs on the lab project with try-plugin's flags. Tested: canaries at startup, prompt and after /compact; deny; reminder; write paths with and without an allow; python3 removed from PATH; mods switched off. I also timed the Python hooks outside Claude.
I added notes.txt and .claude/nsit/rules.jsonl to the lab project. I did not test the interactive terminal or the VS Code panel. No helper agents were used, and nothing in solution/ was touched.

**Files changed:**

In this repo: this entry only. In the sandbox (outside the repo): the throwaway plugins, runner and logs, plus test files in the lab project.

**Where it stands:**

The experiment is done apart from the interactive and VS Code checks, which need them. I reported the results and recommended P-A. Waiting for their decision; nothing is built.
