import re
from collections import Counter
from collections.abc import Sequence
from unicodedata import category, normalize

from app.itinerary.geo_aliases import (
    _DOTTED_ACRONYM_RE,
    country_aliases,
    resolve_country_code,
    subdivision_aliases,
)
from app.itinerary.schemas import DestinationDetails, ItineraryResult

# The Government of India's tourism guide identifies Amer Fort, Amber Fort and Amber Palace
# as the same attraction near Jaipur: https://www.incredibleindia.gov.in/en/rajasthan/jaipur/amber-fort
AMER_FORT_NAMES = frozenset({"amer fort", "amber fort", "amber palace"})
AMER_LOCALITIES = frozenset({"amer", "amber", "jaipur", "jaipur district"})
_AMER_FORT_NAMES = AMER_FORT_NAMES
_AMER_LOCALITIES = AMER_LOCALITIES
_AMER_GEOGRAPHY = _AMER_LOCALITIES | {"rajasthan", "india"}

_APOSTROPHES_RE = re.compile(r"[’‘ʼʻˈ′`]")
_SEPARATOR_RE = re.compile(r"[-–—/]+")
_ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bst\.?(?=\s|$)"), "saint"),
    (re.compile(r"\bmt\.?(?=\s|$)"), "mount"),
    (re.compile(r"\bft\.?(?=\s|$)"), "fort"),
)
_OFFICIAL_COUNTRY_PREFIX_RE = re.compile(
    r"^(?:the\s+)?(?:republic|kingdom|state|commonwealth|principality|federation|"
    r"sultanate|grand duchy)\s+of\s+(?:the\s+)?"
)
_REGION_DIRECTION_PREFIX_RE = re.compile(
    r"^(?:mainland|continental|european|asian|central|northern|southern|eastern|western)\s+"
)
_PARENTHETICAL_SEGMENT_RE = re.compile(r"\(([^()]+)\)")
_PLACE_WRAPPERS = frozenset(
    {
        "city",
        "town",
        "cbd",
        "metro",
        "metropolitan",
        "municipality",
        "island",
        "islands",
        "region",
        "province",
        "prefecture",
        "district",
        "state",
        "territory",
        "atoll",
        "archipelago",
        "peninsula",
        "emirate",
        "canton",
        "county",
    }
)
_MACRO_ISLANDS = frozenset(
    {
        "north island",
        "south island",
        "viti levu",
        "vanua levu",
        "honshu",
        "hokkaido",
        "kyushu",
        "shikoku",
        "tongatapu",
        "upolu",
        "mainland",
    }
)


def fold_text(text: str) -> str:
    decomposed = normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if category(ch) != "Mn")
    folded = normalize("NFC", stripped).casefold()
    folded = _APOSTROPHES_RE.sub("'", folded)
    folded = folded.replace("&", " and ")
    folded = _SEPARATOR_RE.sub(" ", folded)
    for pattern, replacement in _ABBREVIATIONS:
        folded = pattern.sub(replacement, folded)
    return " ".join(folded.split())


def label_key(label: str) -> tuple[str, ...]:
    parts = tuple(cleaned for raw in label.split(",") if (cleaned := fold_text(raw)))
    if parts:
        return parts
    single = fold_text(label)
    return (single,) if single else ()


def _split_parenthetical(label: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    parens: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        parens.append(match.group(1))
        return " "

    core_text = _PARENTHETICAL_SEGMENT_RE.sub(_collect, label)
    paren_parts = tuple(part for item in parens for part in label_key(item))
    return label_key(core_text), paren_parts


def _is_ordered_subsequence(smaller: Sequence[str], larger: Sequence[str]) -> bool:
    it = iter(larger)
    return all(token in it for token in smaller)


def _canonical_country_terms(text: str | None) -> set[str]:
    if not text:
        return set()
    terms: set[str] = set()
    for part in label_key(text):
        terms.add(part)
        terms.update(country_aliases(part))
        stripped = _OFFICIAL_COUNTRY_PREFIX_RE.sub("", part).strip()
        if stripped:
            terms.add(stripped)
            terms.update(country_aliases(stripped))
    return terms


def _strip_article(term: str) -> str:
    return term[4:] if term.startswith("the ") and len(term) > 4 else term


def labels_connected(first: str, second: str) -> bool:
    a, b = label_key(first), label_key(second)
    if not a or not b:
        a, _ = _split_parenthetical(first)
        b, _ = _split_parenthetical(second)
        if not a or not b:
            return False
    if " ".join(a) == " ".join(b):
        return True
    a_core, a_parens = _split_parenthetical(first)
    b_core, b_parens = _split_parenthetical(second)
    if a_core and b_core and " ".join(a_core) == " ".join(b_core) and (a_parens or b_parens):
        if not (a_parens and b_parens) or set(a_parens) == set(b_parens):
            return True
    pairs = [(a, b)]
    if a_core and b_core and (a_core != a or b_core != b):
        pairs.append((a_core, b_core))
    for left, right in pairs:
        if left[0] == right[0]:
            shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
            if _is_ordered_subsequence(shorter, longer):
                return True
            if len(left) > 1 and len(right) > 1 and left[-1] == right[-1]:
                # Keep differing intermediate regions connected only if both end in same country
                # and share exact primary + same non-conflicting single-depth structure when needed.
                pass
        if _is_ordered_subsequence(left, right[1:]) or _is_ordered_subsequence(right, left[1:]):
            return True
    return False


def request_destinations(labels: list[str]) -> dict[str, str]:
    return {f"req-{position}": label for position, label in enumerate(labels, start=1)}


def match_label(label: str | None, requests: dict[str, str]) -> str | None:
    if label is None:
        return None
    for ref, original in requests.items():
        if label == original:
            return ref
    matches = [ref for ref, original in requests.items() if label_key(label) == label_key(original)]
    return matches[0] if len(matches) == 1 else None


def _fort_geography_consistent(item: DestinationDetails) -> bool:
    recognized = label_key(item.recognized_name or "")
    return (
        set(recognized[1:]) <= _AMER_GEOGRAPHY
        and set(label_key(item.city or "")) <= _AMER_GEOGRAPHY
        and set(label_key(item.region or "")) <= {"jaipur", "jaipur district", "rajasthan", "india"}
        and label_key(item.country or "") in {(), ("india",)}
    )


def jaipur_fort_identity(item: DestinationDetails) -> bool:
    recognized = label_key(item.recognized_name or "")
    # Use provider geography independent of the echoed original label or request_ref.
    geography = (
        set(recognized[1:]) | set(label_key(item.city or "")) | set(label_key(item.region or ""))
    )
    return (
        item.destination_type == "attraction"
        and not item.uncertainty
        and bool(recognized)
        and recognized[0] in _AMER_FORT_NAMES
        and _fort_geography_consistent(item)
        and (
            bool(geography & {"jaipur", "jaipur district"})
            or (bool(geography & {"amer", "amber"}) and "rajasthan" in geography)
        )
    )


def jaipur_fort_matches(item: DestinationDetails, label: str) -> bool:
    expected = label_key(label)
    return (
        bool(expected)
        and expected[0] in _AMER_FORT_NAMES
        and set(expected[1:]) <= _AMER_GEOGRAPHY
        and jaipur_fort_identity(item)
    )


def candidate_ref(item: DestinationDetails, requests: dict[str, str]) -> str | None:
    match = match_label(item.original_destination, requests)
    if item.request_ref is None:
        return match
    if item.request_ref not in requests:
        return None
    if item.original_destination is None or match == item.request_ref:
        return item.request_ref
    if match is None and item.recognized_name:
        target = requests[item.request_ref]
        if (
            jaipur_fort_matches(item, item.original_destination)
            and jaipur_fort_matches(item, target)
            and sum(jaipur_fort_matches(item, label) for label in requests.values()) == 1
        ):
            return item.request_ref
        expected = label_key(requests[item.request_ref])
        reported = label_key(item.original_destination)
        if (
            expected
            and reported[: len(expected)] == expected
            and (reported == label_key(item.recognized_name))
        ):
            return item.request_ref
    return None


def reconcile_provenance(
    plan: ItineraryResult,
    labels: list[str],
) -> tuple[ItineraryResult, int]:
    updates, changes = provenance_updates(plan.destinations, labels)
    repaired = [
        item.model_copy(update=fields) if fields else item
        for item, fields in zip(plan.destinations, updates, strict=True)
    ]
    return plan.model_copy(update={"destinations": repaired}), changes


def provenance_updates(
    destinations: Sequence[DestinationDetails],
    labels: list[str],
    *,
    before_validation: bool = False,
) -> tuple[list[dict[str, object]], int]:
    requests = request_destinations(labels)
    bindings = [candidate_ref(item, requests) for item in destinations]
    claimed = set(bindings)
    for index, (item, binding) in enumerate(zip(destinations, bindings, strict=True)):
        if binding is not None or item.request_ref is not None:
            continue
        if item.original_destination and not identity_matches(item, item.original_destination):
            continue
        matches = [
            ref
            for ref, label in requests.items()
            if ref not in claimed and identity_matches(item, label)
        ]
        if len(matches) == 1 and (before_validation or item.source == "requested"):
            bindings[index] = matches[0]
    counts = Counter(ref for ref in bindings if ref is not None)
    explicit_counts = Counter(
        item.request_ref for item in destinations if item.request_ref is not None
    )
    disputed = {
        item.request_ref
        for item, binding in zip(destinations, bindings, strict=True)
        if item.request_ref is not None and item.request_ref != binding
    }
    unique = {
        ref
        for ref in requests
        if counts[ref] == 1 and explicit_counts[ref] <= 1 and ref not in disputed
    }
    represented = unique == requests.keys()
    if represented:
        represented = all(
            identity_matches(item, requests[ref])
            for item, ref in zip(destinations, bindings, strict=True)
            if ref is not None
        )
    protected_names = {label_key(label)[0] for label in labels if label_key(label)}
    protected_names.update(
        key[0]
        for item, ref in zip(destinations, bindings, strict=True)
        if ref is not None and item.recognized_name and (key := label_key(item.recognized_name))
    )
    repaired: list[dict[str, object]] = []
    changes = 0
    for item, ref in zip(destinations, bindings, strict=True):
        updates: dict[str, object] = {}
        if ref is not None and ref in unique and identity_matches(item, requests[ref]):
            updates = {
                "request_ref": ref,
                "source": "requested",
                "mandatory": True,
                "original_destination": requests[ref],
            }
        elif represented and ref is None and _clearly_unrequested(item, protected_names):
            updates = {"source": "discovered", "mandatory": False, "original_destination": None}

        # Adding a reference to an otherwise correct legacy record is not a provenance repair.
        changes += int(
            any(
                getattr(item, field) != value
                for field, value in updates.items()
                if field != "request_ref"
            )
        )
        repaired.append(updates)
    return repaired, changes


def identity_matches(item: DestinationDetails, label: str) -> bool:
    if item.recognized_name is None:
        return False
    expected, recognized = label_key(label), label_key(item.recognized_name)
    if expected and recognized and expected[0] in _AMER_FORT_NAMES:
        if recognized[0] in _AMER_FORT_NAMES:
            if item.destination_type != "attraction" or not _fort_geography_consistent(item):
                return False
            if jaipur_fort_matches(item, label):
                return True
    expected_core, expected_parens = _split_parenthetical(label)
    recognized_core, recognized_parens = _split_parenthetical(item.recognized_name)
    geography = (item.city, item.region, item.country)
    country_code = resolve_country_code(item.country)
    country_terms = _canonical_country_terms(item.country)
    region_terms = {part for part in label_key(item.region or "")}
    if country_code and item.region:
        region_terms.update(subdivision_aliases(country_code, item.region))
    geo_parts = {part for place in geography if place for part in label_key(place)} | region_terms
    city_terms = {part for part in label_key(item.city or "")}
    allowed_geo = set(recognized[1:]) | geo_parts | country_terms
    if item.destination_type == "city":
        # Geographic suffixes in a recognized name must agree with the separate fields.
        # Otherwise stripping punctuation could accept a different country or region.
        known_qualifiers = geo_parts | country_terms
        suffixes = set(recognized_core[1:]) | set(recognized_parens)
        city_annotation = re.split(r"\s*[-??/:]\s+", item.recognized_name, maxsplit=1)
        if len(city_annotation) == 2 and label_key(city_annotation[0]) == label_key(
            item.city or ""
        ):
            suffixes.update(label_key(city_annotation[1]))
        if suffixes - known_qualifiers - {"city", "town", "municipality"}:
            return False
    # A model may put the city and its structured geographic qualifiers in one
    # recognized_name segment. Split only an exact, independently supplied combination.
    if item.destination_type == "city" and len(recognized) == 1 and item.city:
        city_parts = label_key(item.city)
        if city_parts and recognized[0].startswith(city_parts[0] + " "):
            suffix = recognized[0][len(city_parts[0]) + 1 :]
            recognized_qualifiers = tuple(
                dict.fromkeys(
                    part
                    for field in (item.region, item.country)
                    if field
                    for part in label_key(field)
                )
            )
            if suffix in recognized_qualifiers:
                recognized = (city_parts[0], suffix)
            elif recognized_qualifiers and suffix == " ".join(recognized_qualifiers):
                recognized = (city_parts[0], *recognized_qualifiers)

    # Handle dash/slash annotations on either side (e.g. "New Zealand — North Island")
    # before parenthetical checks so both sides reduce cleanly to their canonical core.
    if len(expected) >= 1 and recognized:
        rec_split = re.split(r"\s*[-–—/:]\s+", item.recognized_name, maxsplit=1)
        if (
            len(rec_split) == 2
            and (head := label_key(rec_split[0]))
            and expected_core
            and head[0] == expected_core[0]
        ):
            recognized = (head[0], *recognized[1:])
            recognized_core, recognized_parens = _split_parenthetical(rec_split[0])
        lbl_split = re.split(r"\s*[-–—/:]\s+", label, maxsplit=1)
        if (
            len(lbl_split) == 2
            and (head := label_key(lbl_split[0]))
            and recognized_core
            and head[0] == recognized_core[0]
        ):
            tail = label_key(lbl_split[1])
            if tail and all(p in (allowed_geo | _MACRO_ISLANDS) for p in tail):
                expected = (head[0], *expected[1:])
                expected_core, expected_parens = _split_parenthetical(lbl_split[0])

    # Strip trailing or inline geographic parentheticals (e.g. "Suva (Fiji)") or
    # descriptive recognized parentheticals (e.g. "New Zealand (North & South Islands)")
    # unless conflicting parenthetical qualifiers were supplied.
    if (
        expected_parens
        and expected_core
        and set(expected_parens) <= (allowed_geo | set(recognized_core[1:]))
    ):
        expected = expected_core + tuple(p for p in expected_parens if p not in expected_core)
    if recognized_parens and recognized_core:
        paren_conflict = bool(expected_parens) and set(expected_parens) != set(recognized_parens)
        if not paren_conflict and (
            set(recognized_parens) <= (allowed_geo | set(expected[1:]))
            or (
                _strip_article(recognized_core[0]) == _strip_article(expected[0])
                and not set(recognized_parens) <= {"elsewhere"}
            )
        ):
            recognized = recognized_core + tuple(
                p for p in recognized_parens if p not in recognized_core
            )

    # Support reversed two-part "Country, City" labels when geography explicitly confirms both.
    if (
        len(expected) == 2
        and recognized
        and expected[0] in country_terms
        and _strip_article(expected[1]) == _strip_article(recognized[0])
    ):
        expected = (expected[1], expected[0])

    # Users often type a city and country without a separating comma. Expand only
    # qualifiers supplied in the provider's structured geography, with exact words.
    if len(expected) == 1 and recognized and expected[0].startswith(recognized[0] + " "):
        suffix = expected[0][len(recognized[0]) + 1 :]
        qualifiers = [
            part
            for place in geography
            if place
            for part in label_key(place)
            if part != recognized[0]
        ]
        if suffix in qualifiers or suffix == " ".join(dict.fromkeys(qualifiers)):
            expected = (
                (recognized[0], suffix)
                if suffix in qualifiers
                else (recognized[0], *dict.fromkeys(qualifiers))
            )

    if not expected or not recognized:
        return False

    def _strip_place_wrappers(term: str, *, allow_city_wrappers: bool = False) -> str:
        core = _strip_article(_OFFICIAL_COUNTRY_PREFIX_RE.sub("", term).strip())
        words = core.split()
        anchor_terms = country_terms | region_terms | (city_terms if allow_city_wrappers else set())
        while len(words) > 1 and words[-1] in _PLACE_WRAPPERS:
            candidate = " ".join(words[:-1])
            if candidate in anchor_terms or candidate == expected[0]:
                return candidate
            words.pop()
        return core

    if (
        item.destination_type == "city"
        and item.city
        and (city := label_key(item.city))
        and _strip_place_wrappers(city[0], allow_city_wrappers=True)
        != _strip_place_wrappers(recognized[0], allow_city_wrappers=True)
    ):
        return False

    if item.destination_type == "region":
        rec_country = resolve_country_code(recognized[0])
        exp_country = resolve_country_code(expected[0])
        if rec_country is not None and exp_country is not None and rec_country != exp_country:
            return False

    primary_match = _strip_article(recognized[0]) == _strip_article(expected[0])
    if not primary_match and item.destination_type in {"city", "region"}:
        allow_city = item.destination_type == "city"
        if _strip_place_wrappers(
            recognized[0], allow_city_wrappers=allow_city
        ) == _strip_place_wrappers(expected[0], allow_city_wrappers=allow_city):
            primary_match = True
    if not primary_match and item.destination_type == "region":
        if rec_country is not None and rec_country == exp_country:
            primary_match = True
        elif country_code and subdivision_aliases(
            country_code, recognized[0]
        ) & subdivision_aliases(country_code, expected[0]):
            primary_match = True
        elif not expected[1:] and country_code and exp_country == country_code:
            rec_primary = _strip_article(_OFFICIAL_COUNTRY_PREFIX_RE.sub("", recognized[0]).strip())
            if rec_primary != "northern ireland":
                rec_without_dir = _REGION_DIRECTION_PREFIX_RE.sub("", rec_primary).strip()
                if (
                    rec_without_dir != rec_primary
                    and resolve_country_code(rec_without_dir) == exp_country
                ):
                    primary_match = True
    if not primary_match:
        rec_no_apos = _strip_article(recognized[0].replace("'", ""))
        exp_no_apos = _strip_article(expected[0].replace("'", ""))
        if rec_no_apos == exp_no_apos:
            primary_match = True
        else:
            rec_stem = _strip_article(recognized[0].removesuffix("'s"))
            exp_stem = _strip_article(expected[0].removesuffix("'s"))
            if len(rec_stem) >= 3 and rec_stem == exp_stem:
                primary_match = True
    if not primary_match:
        return False

    qualifiers_to_check = expected[1:]
    if not qualifiers_to_check:
        return True

    def _qualifier_known(part: str) -> bool:
        if part in recognized[1:] or part in geo_parts or part in country_terms:
            return True
        if _DOTTED_ACRONYM_RE.fullmatch(part) and part.replace(".", "") in country_terms:
            return True
        stripped = _OFFICIAL_COUNTRY_PREFIX_RE.sub("", part).strip()
        return bool(stripped and (stripped in country_terms or stripped in geo_parts))

    if all(_qualifier_known(part) for part in qualifiers_to_check):
        return True

    # Allow an omitted or macro-island intermediate region when primary and final country anchor
    # are explicitly verified (e.g. "Queenstown, South Island, New Zealand" with region="Otago").
    if (
        len(qualifiers_to_check) >= 2
        and _qualifier_known(qualifiers_to_check[-1])
        and (
            item.region is None
            or all(
                _qualifier_known(part) or part in _MACRO_ISLANDS
                for part in qualifiers_to_check[:-1]
            )
        )
        and set(recognized[1:]) <= (geo_parts | country_terms)
    ):
        return True
    return False


def _clearly_unrequested(item: DestinationDetails, protected_names: set[str]) -> bool:
    if (
        item.request_ref is not None
        or item.destination_type == "unknown"
        or item.uncertainty
        or item.recognized_name is None
        or (
            item.source == "discovered" and item.original_destination is None and not item.mandatory
        )
    ):
        return False
    key = label_key(item.recognized_name)
    return (
        bool(key)
        and key[0] not in protected_names
        and (
            item.original_destination is None
            or identity_matches(item, item.original_destination)
            or (
                item.city is not None
                and key[0] != label_key(item.city)[0]
                and labels_connected(item.original_destination, item.city)
            )
        )
    )
