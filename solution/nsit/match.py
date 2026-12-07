"""Keyword matching for task rules. Simple and predictable on purpose.

Words are split at non-word characters and lower-cased. Both sides are stemmed by stripping one
common suffix (deployment, deploying, deployed -> deploy), then a final e when 4+ letters stay
(release, releasing, released -> releas). A keyword word matches a text word when
the text word's stem starts with the keyword's stem, and only stems of 4+ letters prefix-match;
shorter ones must be equal. Matching is from the start of a word, so `test` never matches `attest`
and `deploy` never matches `dependency`. A multi-word keyword (`make deploy`) must match
consecutive words.

Bash commands are matched differently: a task rule's `commands` match only when the shell command
actually runs one of them (see `runs`), never on a keyword alone, so `grep -r deploy .` passes.
"""
import os
import re
import shlex

_SUFFIXES = ("ments", "ment", "ings", "ing", "ions", "ion", "ed", "es", "s")
_STOP = {"the", "and", "for", "with", "from", "into", "this", "that", "when", "before", "after",
         "about", "doing", "work", "working", "making", "writing", "something", "things"}
MIN_PREFIX = 4


def words(text):
    return [w for w in re.findall(r"[^\W_]+", (text or "").lower(), re.U)]


def stem(word):
    w = word.lower()
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    if w.endswith("e") and len(w) >= 5:  # release, releasing, released -> releas
        w = w[:-1]
    return w


def _word_hit(kw_stem, text_stem):
    if len(kw_stem) >= MIN_PREFIX:
        return text_stem.startswith(kw_stem)
    return text_stem == kw_stem


def phrase_in(phrase, text_stems):
    ks = [stem(w) for w in words(phrase)]
    if not ks:
        return False
    n = len(ks)
    for i in range(len(text_stems) - n + 1):
        if all(_word_hit(ks[j], text_stems[i + j]) for j in range(n)):
            return True
    return False


def count_hits(phrases, text):
    stems = [stem(w) for w in words(text)]
    return sum(1 for p in phrases if phrase_in(p, stems))


def task_keywords(scope):
    kws = [k for k in scope.get("keywords") or [] if isinstance(k, str) and k.strip()]
    if kws:
        return kws
    return [w for w in words(scope.get("task", "")) if len(w) >= 5 and w not in _STOP]


def rule_commands(scope):
    """The shell commands that do the task. Empty means the rule never matches a Bash command."""
    return [k.strip() for k in scope.get("commands") or [] if isinstance(k, str) and k.strip()]


_SEPARATORS = set(";&|()\n`")
_WRAPPERS = {"sudo", "env", "time", "nohup", "exec", "command", "builtin", "nice", "then", "do", "else",
             "!", "{", "xargs"}
_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "source", ".", "python", "python3", "node", "ruby", "perl"}
_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _tokens(command):
    lex = shlex.shlex(command.replace("$(", " ( "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:  # unbalanced quotes: a plain split is still better than nothing
        return command.replace("$(", " ( ").split()


def simple_commands(command):
    """The argv of each simple command in a shell line, wrappers and VAR=value prefixes dropped."""
    out, cur = [], []
    for tok in _tokens(command.replace("\r", "\n").replace("\n", " ; ")):
        if tok and all(c in _SEPARATORS for c in tok):
            out.append(cur)
            cur = []
        elif tok and all(c in "<>&0123456789" for c in tok) and any(c in "<>" for c in tok):
            cur.append(None)  # a redirection: the next word is its target, not an argument
        else:
            cur.append(tok)
    out.append(cur)
    cmds = []
    for argv in out:
        words, skip = [], False
        for tok in argv:
            if tok is None:
                skip = True
            elif skip:
                skip = False
            else:
                words.append(tok)
        wrapped = False
        while words and (words[0] in _WRAPPERS or _ASSIGN.match(words[0]) or
                         (wrapped and words[0].startswith("-"))):
            wrapped = wrapped or words[0] in _WRAPPERS
            words.pop(0)  # sudo -E make deploy, env FOO=1 make deploy
        if words:
            cmds.append(words)
    return cmds


def _prog(word):
    return os.path.basename(word.rstrip("/")) or word


def _runs_one(rule, argv):
    want = rule.split()
    if not want:
        return False
    opts = [w for w in want[1:] if w.startswith("-")]
    want = want[:1] + [w for w in want[1:] if not w.startswith("-")]  # words in order; options anywhere
    prog = _prog(argv[0])
    if prog in _SHELLS and "-c" in argv[1:-1]:  # bash -c "make deploy"
        return runs(rule, argv[argv.index("-c", 1) + 1])
    args = [a for a in argv[1:] if not a.startswith("-")]
    if prog in _SHELLS and prog != _prog(want[0]) and args:
        prog, args = _prog(args[0]), args[1:]  # bash deploy.sh, python3 scripts/release.py
    if prog != _prog(want[0]):
        return False
    # an option the rule names must be on the line too: "git commit --no-verify" is not every git commit
    given = argv[1:]
    if not all(any(a == o or a.startswith(o + "=") for a in given) for o in opts):
        return False
    it = iter(args)
    return all(any(a == w for a in it) for w in want[1:])  # the rest, in order


def runs(rule_command, command):
    """True when the shell line runs `rule_command` (program plus its words, in order)."""
    return any(_runs_one(rule_command, argv) for argv in simple_commands(command or ""))


def count_runs(rule_cmds, command):
    return sum(1 for c in rule_cmds if runs(c, command))
