import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from unicodedata import category, normalize

_DATA_DIR = Path(__file__).resolve().parent / "data"
_APOSTROPHES_RE = re.compile(r"[’‘ʼʻˈ′`]")
_SEPARATOR_RE = re.compile(r"[-–—/]+")
_ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bst\.?(?=\s|$)"), "saint"),
    (re.compile(r"\bmt\.?(?=\s|$)"), "mount"),
    (re.compile(r"\bft\.?(?=\s|$)"), "fort"),
)
_DOTTED_ACRONYM_RE = re.compile(r"(?:[a-z]\.){2,}")
_OFFICIAL_PREFIX_RE = re.compile(
    r"^(?:the\s+)?(?:republic|kingdom|state|commonwealth|principality|federation|"
    r"sultanate|grand duchy)\s+of\s+(?:the\s+)?"
)


def _fold_geo_text(text: str) -> str:
    decomposed = normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if category(ch) != "Mn")
    folded = normalize("NFC", stripped).casefold()
    folded = _APOSTROPHES_RE.sub("'", folded)
    folded = folded.replace("&", " and ")
    folded = _SEPARATOR_RE.sub(" ", folded)
    for pattern, replacement in _ABBREVIATIONS:
        folded = pattern.sub(replacement, folded)
    return " ".join(folded.split())


def _normalize_acronym_dots(term: str) -> str:
    if _DOTTED_ACRONYM_RE.fullmatch(term):
        return term.replace(".", "")
    return term


@lru_cache(maxsize=1)
def _load_country_index() -> tuple[dict[str, str], dict[str, frozenset[str]]]:
    """Load ISO 3166-1 country names and official/alt aliases from bundled dataset."""
    raw = json.loads((_DATA_DIR / "countries.json").read_text(encoding="utf-8"))
    alias_to_code: dict[str, str] = {}
    code_to_aliases: dict[str, frozenset[str]] = {}
    ambiguous: set[str] = set()

    for entry in raw:
        code = str(entry["cca2"]).casefold()
        terms: set[str] = {code, str(entry["cca3"]).casefold()}
        for name in entry.get("names", ()):
            folded = _fold_geo_text(str(name))
            if not folded:
                continue
            terms.add(folded)
            if folded.startswith("the ") and len(folded) > 4:
                terms.add(folded[4:])
        frozen = frozenset(terms)
        code_to_aliases[code] = frozen
        for term in frozen:
            existing = alias_to_code.get(term)
            if existing is not None and existing != code:
                ambiguous.add(term)
            else:
                alias_to_code[term] = code

    for term in ambiguous:
        alias_to_code.pop(term, None)
    return alias_to_code, code_to_aliases


@lru_cache(maxsize=1)
def _load_subdivision_index() -> dict[str, dict[str, frozenset[str]]]:
    """Load ISO 3166-2 subdivision names and codes keyed by country code."""
    raw = json.loads((_DATA_DIR / "subdivisions.json").read_text(encoding="utf-8"))
    by_country: dict[str, dict[str, frozenset[str]]] = {}
    for country_code, rows in raw.items():
        cc = str(country_code).casefold()
        term_groups: dict[str, set[str]] = defaultdict(set)
        for row in rows:
            aliases = frozenset(
                folded for item in row if item and (folded := _fold_geo_text(str(item)))
            )
            if not aliases:
                continue
            for alias in aliases:
                term_groups[alias].update(aliases)
        by_country[cc] = {alias: frozenset(group) for alias, group in term_groups.items()}
    return by_country


def resolve_country_code(text: str | None) -> str | None:
    if not text:
        return None
    alias_to_code, _ = _load_country_index()
    for segment in text.split(","):
        folded = _fold_geo_text(segment)
        if not folded:
            continue
        candidates = (
            folded,
            _normalize_acronym_dots(folded),
            _OFFICIAL_PREFIX_RE.sub("", folded).strip(),
        )
        for candidate in candidates:
            if not candidate:
                continue
            if candidate in alias_to_code:
                return alias_to_code[candidate]
            if candidate.startswith("the ") and len(candidate) > 4:
                trimmed = candidate[4:]
                if trimmed in alias_to_code:
                    return alias_to_code[trimmed]
    return None


def country_aliases(text: str | None) -> frozenset[str]:
    if not text:
        return frozenset()
    _, code_to_aliases = _load_country_index()
    code = resolve_country_code(text)
    if code is None:
        return frozenset()
    return code_to_aliases.get(code, frozenset())


def same_country(first: str | None, second: str | None) -> bool:
    left = resolve_country_code(first)
    right = resolve_country_code(second)
    return left is not None and left == right


def is_known_country_alias(country_code: str, term: str) -> bool:
    _, code_to_aliases = _load_country_index()
    aliases = code_to_aliases.get(country_code.casefold(), frozenset())
    folded = _fold_geo_text(term)
    if not folded:
        return False
    candidates = {
        folded,
        _normalize_acronym_dots(folded),
        _OFFICIAL_PREFIX_RE.sub("", folded).strip(),
    }
    if folded.startswith("the ") and len(folded) > 4:
        candidates.add(folded[4:])
    return any(candidate and candidate in aliases for candidate in candidates)


def subdivision_aliases(country_code: str | None, text: str | None) -> frozenset[str]:
    if not country_code or not text:
        return frozenset()
    country_map = _load_subdivision_index().get(country_code.casefold())
    if not country_map:
        return frozenset()
    terms: set[str] = set()
    for segment in text.split(","):
        folded = _fold_geo_text(segment)
        if not folded:
            continue
        terms.add(folded)
        if folded in country_map:
            terms.update(country_map[folded])
    return frozenset(terms)
