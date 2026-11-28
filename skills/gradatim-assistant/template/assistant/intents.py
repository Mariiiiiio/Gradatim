"""Rule-based question parser. Pure: no database, no network, no model calls."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from assistant.lexicon import ARITY, PRIORITY, STOPWORDS, TERMS, Intent

__all__ = ["ARITY", "Intent", "Lexicon", "Parsed", "Token", "build_lexicon", "lexicon", "parse"]

_CJK = re.compile(r"[⺀-⿟　-〿぀-ヿ㄀-ㇿ㐀-䶿一-鿿가-힯"
                  r"豈-﫿︰-﹏]")
_NOT_ID_CHAR = re.compile(r"[^\w\-.]+")
_ID_EDGE = ".-_"
_ID_SEPARATORS = "-._"
_ASCII_WORD = r"A-Za-z0-9_\-."


@dataclass(frozen=True)
class Lexicon:
    pattern: re.Pattern
    intent_of: dict[str, Intent]
    category_of: dict[str, str]

    def is_term(self, word: str) -> bool:
        w = word.casefold()
        return w in self.intent_of or w in self.category_of


@dataclass(frozen=True)
class Token:
    text: str
    # A strong token has a digit or an internal separator, so it can only be an ID or code.
    # A weak one is an all-caps word that may be a code or just emphasis.
    strong: bool


@dataclass(frozen=True)
class Parsed:
    text: str
    lang: str
    intent: Intent
    keywords: tuple[str, ...]
    codes: tuple[Token, ...]
    categories: tuple[str, ...]
    terms: tuple[str, ...]


def _term_regex(term: str) -> str:
    body = r"\s+".join(re.escape(part) for part in term.split())
    if term.isascii():
        return rf"(?<![{_ASCII_WORD}]){body}(?![{_ASCII_WORD}])"
    return body


def build_lexicon(domain) -> Lexicon:
    intent_of: dict[str, Intent] = {}
    for intent, by_lang in TERMS.items():
        for words in by_lang.values():
            for w in words:
                intent_of[w.casefold()] = intent
    category_of: dict[str, str] = {}
    for c in domain.categories:
        words = [c.key, c.key.replace("_", " "), *c.label.values(), *domain.synonyms.get(c.key, ())]
        words += [w + "s" for w in words if w.isascii() and w.replace(" ", "").isalpha()]
        for w in words:
            category_of[w.casefold()] = c.key
    for w in category_of:
        intent_of.pop(w, None)
    terms = sorted({*intent_of, *category_of}, key=lambda t: (-len(t), t))
    pattern = re.compile("|".join(_term_regex(t) for t in terms))
    return Lexicon(pattern, intent_of, category_of)


@lru_cache(maxsize=1)
def lexicon() -> Lexicon:
    from core.registry import get_domain
    return build_lexicon(get_domain())


def _tokens(text: str) -> list[str]:
    spaced = _CJK.sub(" ", text)
    return [t.strip(_ID_EDGE) for t in _NOT_ID_CHAR.split(spaced) if t.strip(_ID_EDGE)]


def _classify(word: str, lex: Lexicon) -> Token | str | None:
    if lex.is_term(word) or word.casefold() in STOPWORDS:
        return None
    if any(ch.isdigit() for ch in word) or any(ch in _ID_SEPARATORS for ch in word):
        return Token(word, strong=True)
    if len(word) >= 2 and word.isalpha() and word.isupper():
        return Token(word, strong=False)
    return word.casefold() if len(word) >= 2 else None


def _choose(found: set[Intent], codes, categories, terms) -> Intent:
    if Intent.WRITE in found:
        return Intent.WRITE
    for intent in PRIORITY:
        if intent in found:
            return intent
    if codes or categories or terms:
        return Intent.SEARCH
    return Intent.UNKNOWN


def parse(question: str, lex: Lexicon) -> Parsed:
    text = unicodedata.normalize("NFKC", question).strip()
    folded = text.casefold()
    keywords, categories, found = [], [], set()
    for m in lex.pattern.finditer(folded):
        word = re.sub(r"\s+", " ", m.group(0))
        if word in lex.category_of:
            if lex.category_of[word] not in categories:
                categories.append(lex.category_of[word])
        else:
            found.add(lex.intent_of[word])
            keywords.append(word)
    codes, terms = [], []
    for word in _tokens(text):
        kind = _classify(word, lex)
        if isinstance(kind, Token):
            if kind not in codes:
                codes.append(kind)
        elif kind and kind not in terms:
            terms.append(kind)
    lang = "zh-TW" if _CJK.search(text) else "en"
    intent = _choose(found, tuple(codes), tuple(categories), tuple(terms))
    return Parsed(text, lang, intent, tuple(keywords), tuple(codes), tuple(categories), tuple(terms))
