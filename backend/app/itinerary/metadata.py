from pydantic import ValidationError

from app.itinerary.provenance import provenance_updates
from app.itinerary.schemas import DestinationDetails, ImageSearchHint


class MetadataPreparation:
    """Repair only backend-owned fields in one provider response before strict validation."""

    def __init__(self, labels: list[str]) -> None:
        self.labels = labels
        self.provenance_repairs = 0
        self.image_hint_repairs = 0

    def __call__(self, payload: object) -> object:
        if not isinstance(payload, dict) or not isinstance(
            rows := payload.get("destinations"), list
        ):
            return payload
        try:
            details = [
                DestinationDetails.model_validate(
                    {key: row[key] for key in DestinationDetails.model_fields if key in row},
                    strict=True,
                )
                for row in rows
                if isinstance(row, dict)
            ]
        except ValidationError:
            # Unknown structure or wrong field types must reach the strict parser intact.
            return payload
        if len(details) != len(rows):
            return payload

        updates, self.provenance_repairs = provenance_updates(
            details,
            self.labels,
            before_validation=True,
        )
        prepared = []
        for row, before, fields in zip(rows, details, updates, strict=True):
            item = before.model_copy(update=fields)
            current_hint = row.get("image_search")
            resolved = (
                not item.uncertainty
                and bool(item.recognized_name)
                and item.destination_type != "unknown"
                and (
                    (
                        item.source == "discovered"
                        and item.request_ref is None
                        and item.original_destination is None
                        and not item.mandatory
                    )
                    or (item.source == "requested" and "request_ref" in fields)
                )
            )
            if resolved and not (
                isinstance(current_hint, dict)
                and current_hint.keys() - ImageSearchHint.model_fields.keys()
            ):
                hint = canonical_image_hint(item)
                if "image_search" not in row or current_hint != hint:
                    fields["image_search"] = hint
                    self.image_hint_repairs += 1
            prepared.append(row | fields)
        return payload | {"destinations": prepared}


def canonical_image_hint(item: DestinationDetails) -> dict[str, str | None] | None:
    if item.destination_type != "attraction":
        return None
    if not item.recognized_name or not item.city or not item.country:
        return None
    names = [item.recognized_name, item.city, item.region, item.country]
    parts = [name for name in names if name and name.strip()]
    if len(parts) < (4 if item.region is not None else 3):
        return None
    try:
        return ImageSearchHint(
            attraction_name=item.recognized_name,
            city=item.city,
            region=item.region,
            country=item.country,
            query=" ".join(dict.fromkeys(parts)),
        ).model_dump()
    except ValidationError:
        return None
