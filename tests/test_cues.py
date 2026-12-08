import unittest

import _util  # noqa: F401

from nsit import cues


class CueTest(unittest.TestCase):
    def test_every_listed_cue(self):
        for cue in cues.CUES:
            self.assertIsNotNone(cues.find_cue("ok, " + cue + " we do it"), cue)

    def test_real_prompts(self):
        for p in ["Let's keep all dates in UTC; the reports team compares across time zones.",
                  "LET’S KEEP it simple", "From now on, use pnpm.", "We use ruff, not flake8.",
                  "Leave the checkout page alone until the redesign is merged.",
                  "Forget that rule about tabs.", "That's no longer true.", "Don't ever push to main."]:
            self.assertIsNotNone(cues.find_cue(p), p)

    def test_no_bare_dont(self):
        for p in ["Don't touch that file.", "Don't", "don't run the tests yet, just fix the bug",
                  "Just for this fix, skip the tests.", "Read README.md and summarise the setup.",
                  "nevertheless it works", "the remembered value", ""]:
            self.assertIsNone(cues.find_cue(p), p)
        self.assertIsNone(cues.find_cue(None))


    def test_e168_own_command_and_name(self):
        for p in ["/never-say-it-twice-rp:status", "/plugin install never-say-it-twice-rp@market",
                  "the never-say-it-twice plugin is great", "Never Say It Twice works", "  /remember never x"]:
            self.assertIsNone(cues.prompt_cue(p), p)
        self.assertEqual(cues.prompt_cue("never edit migrations"), "never")
        self.assertEqual(cues.prompt_cue("never-say-it-twice is on; never edit migrations"), "never")
        self.assertIsNone(cues.prompt_cue(None))


if __name__ == "__main__":
    unittest.main()
