"""Keyword matching for task rules. Simple and predictable on purpose.

Words are split at non-word characters and lower-cased. Both sides are stemmed by stripping one
common suffix (deployment, deploying, deployed -> deploy). A keyword word matches a text word when
the text word's stem starts with the keyword's stem, and only stems of 4+ letters prefix-match;
shorter ones must be equal. Matching is from the start of a word, so `test` never matches `attest`
and `deploy` never matches `dependency`. A multi-word keyword (`make deploy`) must match
consecutive words.
"""
import re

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
            return w[: -len(suf)]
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


def command_keywords(scope):
    cmds = [k for k in scope.get("commands") or [] if isinstance(k, str) and k.strip()]
    return cmds or task_keywords(scope)
