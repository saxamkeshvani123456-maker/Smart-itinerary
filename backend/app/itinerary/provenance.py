from collections import Counter
from collections.abc import Sequence
from unicodedata import normalize

from app.itinerary.schemas import DestinationDetails, ItineraryResult

# The Government of India's tourism guide identifies Amer Fort, Amber Fort and Amber Palace
# as the same attraction near Jaipur: https://www.incredibleindia.gov.in/en/rajasthan/jaipur/amber-fort
AMER_FORT_NAMES = frozenset({"amer fort", "amber fort", "amber palace"})
AMER_LOCALITIES = frozenset({"amer", "amber", "jaipur", "jaipur district"})
_AMER_FORT_NAMES = AMER_FORT_NAMES
_AMER_LOCALITIES = AMER_LOCALITIES
_AMER_GEOGRAPHY = _AMER_LOCALITIES | {"rajasthan", "india"}


def label_key(label: str) -> tuple[str, ...]:
    text = normalize("NFC", label).casefold()
    return tuple(" ".join(part.split()) for part in text.split(",") if part.strip()) or (
        (text.strip(),) if text.strip() else ()
    )


def labels_connected(first: str, second: str) -> bool:
    a, b = label_key(first), label_key(second)
    if not a or not b:
        return False
    if " ".join(a) == " ".join(b):
        return True
    if a[0] == b[0]:
        return a[: min(len(a), len(b))] == b[: min(len(a), len(b))]
    return len(a) == 1 and a[0] in b[1:] or len(b) == 1 and b[0] in a[1:]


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
    geography = (item.city, item.region, item.country)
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
    return (
        bool(expected and recognized)
        and recognized[0] == expected[0]
        and not (
            item.destination_type == "city"
            and item.city
            and (city := label_key(item.city))
            and city[0] != recognized[0]
        )
        and all(
            part in recognized[1:]
            or any(place and label_key(place) == (part,) for place in geography)
            for part in expected[1:]
        )
    )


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
        and (item.original_destination is None or identity_matches(item, item.original_destination))
    )
