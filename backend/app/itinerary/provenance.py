from collections import Counter
from unicodedata import normalize

from app.itinerary.schemas import Destination, ItineraryResult


def label_key(label: str) -> tuple[str, ...]:
    text = normalize("NFC", label).casefold()
    return tuple(" ".join(part.split()) for part in text.split(",") if part.strip()) or (
        (text.strip(),) if text.strip() else ()
    )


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


def candidate_ref(item: Destination, requests: dict[str, str]) -> str | None:
    match = match_label(item.original_destination, requests)
    if item.request_ref is None:
        return match
    if item.request_ref not in requests:
        return None
    if item.original_destination is None or match == item.request_ref:
        return item.request_ref
    if match is None and item.recognized_name:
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
    requests = request_destinations(labels)
    bindings = [candidate_ref(item, requests) for item in plan.destinations]
    counts = Counter(ref for ref in bindings if ref is not None)
    explicit_counts = Counter(
        item.request_ref for item in plan.destinations if item.request_ref is not None
    )
    unique = {ref for ref in requests if counts[ref] == 1 and explicit_counts[ref] <= 1}
    represented = unique == requests.keys()
    protected_names = {label_key(label)[0] for label in labels if label_key(label)}
    protected_names.update(
        key[0]
        for item, ref in zip(plan.destinations, bindings, strict=True)
        if ref is not None and item.recognized_name and (key := label_key(item.recognized_name))
    )
    repaired: list[Destination] = []
    changes = 0
    for item, ref in zip(plan.destinations, bindings, strict=True):
        updates: dict[str, object] = {}
        if ref is not None and ref in unique:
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
        repaired.append(item.model_copy(update=updates) if updates else item)
    return plan.model_copy(update={"destinations": repaired}), changes


def _clearly_unrequested(item: Destination, protected_names: set[str]) -> bool:
    if (
        item.request_ref is not None
        or item.source != "requested"
        or item.destination_type == "unknown"
        or item.uncertainty
        or item.original_destination is None
        or item.recognized_name is None
    ):
        return False
    key = label_key(item.recognized_name)
    return (
        bool(key) and key == label_key(item.original_destination) and key[0] not in protected_names
    )
