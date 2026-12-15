import logging
from collections.abc import AsyncIterator

import httpx
import pytest

from app.main import create_app

pytestmark = pytest.mark.anyio
PATH = "/api/v1/travel-requirements/validate"
MINIMAL = {
    "starting_location": "Delhi, India",
    "destinations": ["Agra, India"],
    "traveller_count": 2,
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_minimal_request_reports_defaults(client: httpx.AsyncClient) -> None:
    response = await client.post(PATH, json=MINIMAL)
    defaults: dict[str, object] = {
        "start_date": None,
        "end_date": None,
        "trip_duration_days": None,
        "trip_type": "round_trip",
        "ending_location": "Delhi, India",
        "accommodation": "auto",
        "avoid_preferences": [],
        "special_instructions": None,
    }
    assert response.status_code == 200
    assert response.json() == {
        "normalized_requirements": MINIMAL | defaults,
        "applied_defaults": defaults,
        "derived_values": {},
        "warnings": [],
    }


@pytest.mark.parametrize(
    "destinations",
    [
        ["Agra", "Jaipur"],
        ["Taj Mahal", "Amber Fort"],
        ["Agra", "Amber Fort", "Springfield"],
    ],
)
async def test_destination_labels_are_accepted_in_input_order(
    client: httpx.AsyncClient,
    destinations: list[str],
) -> None:
    response = await client.post(PATH, json=MINIMAL | {"destinations": destinations})
    assert response.status_code == 200
    assert response.json()["normalized_requirements"]["destinations"] == destinations


async def test_full_request_preserves_explicit_values_and_reports_cleanup(
    client: httpx.AsyncClient,
) -> None:
    options = {
        "start_date": " 2028-02-28 ",
        "end_date": "2028-03-01",
        "trip_duration_days": 3,
        "trip_type": " one_way ",
        "ending_location": " Jaipur, India ",
        "accommodation": " auto ",
        "avoid_preferences": [" Overnight travel ", " ", "Overnight travel", "Stairs"],
        "special_instructions": "  Avoid crowds.\nKeep  afternoons flexible.  ",
    }
    response = await client.post(
        PATH,
        json=MINIMAL
        | options
        | {
            "starting_location": " Delhi, India ",
            "destinations": [" Agra, India ", "Taj Mahal", "Agra, India", "Agra", "agra"],
            "traveller_count": 100,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["normalized_requirements"] == MINIMAL | {
        "destinations": ["Agra, India", "Taj Mahal", "Agra", "agra"],
        "traveller_count": 100,
        "start_date": "2028-02-28",
        "end_date": "2028-03-01",
        "trip_duration_days": 3,
        "trip_type": "one_way",
        "ending_location": "Jaipur, India",
        "accommodation": "auto",
        "avoid_preferences": ["Overnight travel", "Stairs"],
        "special_instructions": "Avoid crowds.\nKeep  afternoons flexible.",
    }
    assert data["applied_defaults"] == data["derived_values"] == {}
    assert [item["code"] for item in data["warnings"]] == [
        "duplicates_removed",
        "blank_or_duplicate_preferences_removed",
    ]


async def test_null_and_blank_optional_inputs_use_defaults(client: httpx.AsyncClient) -> None:
    options = {
        "start_date": " ",
        "end_date": None,
        "trip_duration_days": "",
        "trip_type": None,
        "ending_location": " ",
        "accommodation": "",
        "avoid_preferences": " ",
        "special_instructions": "\n",
    }
    response = await client.post(PATH, json=MINIMAL | options)
    default_response = await client.post(PATH, json=MINIMAL)
    assert response.status_code == 200
    assert response.json() == default_response.json()


@pytest.mark.parametrize(
    ("options", "derived", "unspecified"),
    [
        ({"start_date": "2028-02-28", "end_date": "2028-03-01"}, {"trip_duration_days": 3}, []),
        ({"start_date": "2028-02-29", "end_date": "2028-02-29"}, {"trip_duration_days": 1}, []),
        ({"start_date": "2028-02-28", "trip_duration_days": 3}, {"end_date": "2028-03-01"}, []),
        ({"end_date": "2028-03-01", "trip_duration_days": 3}, {"start_date": "2028-02-28"}, []),
        ({"start_date": "2028-02-28"}, {}, ["end_date", "trip_duration_days"]),
        ({"end_date": "2028-03-01"}, {}, ["start_date", "trip_duration_days"]),
        ({"trip_duration_days": 3}, {}, ["start_date", "end_date"]),
    ],
)
async def test_dates_keep_explicit_derived_and_unspecified_values_separate(
    client: httpx.AsyncClient,
    options: dict[str, object],
    derived: dict[str, object],
    unspecified: list[str],
) -> None:
    response = await client.post(PATH, json=MINIMAL | options)
    assert response.status_code == 200
    data = response.json()
    assert data["derived_values"] == derived
    for field, value in (options | derived).items():
        assert data["normalized_requirements"][field] == value
        assert field not in data["applied_defaults"]
    for field in unspecified:
        assert data["normalized_requirements"][field] is None
        assert data["applied_defaults"][field] is None


@pytest.mark.parametrize(
    ("options", "end_location", "defaulted"),
    [
        ({"trip_type": "one_way"}, None, True),
        ({"trip_type": "one_way", "ending_location": "Jaipur"}, "Jaipur", False),
        ({"ending_location": "delhi,  india"}, "delhi,  india", False),
        ({"ending_location": "Delhi"}, "Delhi", False),
    ],
)
async def test_trip_ending_rules(
    client: httpx.AsyncClient,
    options: dict[str, str],
    end_location: str | None,
    defaulted: bool,
) -> None:
    response = await client.post(PATH, json=MINIMAL | options)
    assert response.status_code == 200
    data = response.json()
    assert data["normalized_requirements"]["ending_location"] == end_location
    assert ("ending_location" in data["applied_defaults"]) is defaulted


@pytest.mark.parametrize("value", ["auto", "standard", "affordable", "luxury", "hostel", "resort"])
async def test_supported_accommodation_is_explicit(client: httpx.AsyncClient, value: str) -> None:
    response = await client.post(PATH, json=MINIMAL | {"accommodation": value})
    assert response.status_code == 200
    assert response.json()["normalized_requirements"]["accommodation"] == value
    assert "accommodation" not in response.json()["applied_defaults"]


@pytest.mark.parametrize(
    ("options", "field", "code"),
    [
        ({"starting_location": " "}, ["starting_location"], "string_too_short"),
        ({"starting_location": "x" * 201}, ["starting_location"], "string_too_long"),
        ({"destinations": []}, ["destinations"], "too_short"),
        ({"destinations": ["Agra", " "]}, ["destinations", 1], "string_too_short"),
        ({"destinations": [1]}, ["destinations", 0], "string_type"),
        ({"destinations": ["a" * 201]}, ["destinations", 0], "string_too_long"),
        ({"destinations": ["Agra"] * 51}, ["destinations"], "too_long"),
        ({"destinations": "Agra"}, ["destinations"], "list_type"),
        ({"traveller_count": 0}, ["traveller_count"], "greater_than_equal"),
        ({"traveller_count": -1}, ["traveller_count"], "greater_than_equal"),
        ({"traveller_count": 101}, ["traveller_count"], "less_than_equal"),
        ({"traveller_count": 1.5}, ["traveller_count"], "int_type"),
        ({"traveller_count": 1.0}, ["traveller_count"], "int_type"),
        ({"traveller_count": True}, ["traveller_count"], "int_type"),
        ({"traveller_count": "2"}, ["traveller_count"], "int_type"),
        ({"traveller_count": None}, ["traveller_count"], "int_type"),
        ({"start_date": "2027-02-29"}, ["start_date"], "invalid_iso_date"),
        ({"start_date": "2028-2-29"}, ["start_date"], "invalid_iso_date"),
        ({"end_date": "2028-02-29T00:00:00"}, ["end_date"], "invalid_iso_date"),
        ({"end_date": 1234}, ["end_date"], "invalid_iso_date"),
        ({"trip_duration_days": 0}, ["trip_duration_days"], "greater_than_equal"),
        ({"trip_duration_days": -1}, ["trip_duration_days"], "greater_than_equal"),
        ({"trip_duration_days": True}, ["trip_duration_days"], "int_type"),
        ({"trip_duration_days": 1.5}, ["trip_duration_days"], "int_type"),
        ({"trip_duration_days": "2"}, ["trip_duration_days"], "int_type"),
        (
            {"start_date": "9999-12-31", "trip_duration_days": 2},
            ["trip_duration_days"],
            "date_out_of_range",
        ),
        (
            {"end_date": "0001-01-01", "trip_duration_days": 2},
            ["trip_duration_days"],
            "date_out_of_range",
        ),
        ({"start_date": "2028-03-02", "end_date": "2028-03-01"}, ["end_date"], "date_order"),
        (
            {"start_date": "2028-02-28", "end_date": "2028-03-01", "trip_duration_days": 2},
            ["trip_duration_days"],
            "duration_conflict",
        ),
        ({"ending_location": "Mumbai"}, ["ending_location"], "round_trip_location_conflict"),
        (
            {
                "starting_location": "Springfield, Illinois",
                "ending_location": "Springfield, Missouri",
            },
            ["ending_location"],
            "round_trip_location_conflict",
        ),
        ({"trip_type": "return"}, ["trip_type"], "literal_error"),
        ({"accommodation": "premium"}, ["accommodation"], "literal_error"),
        ({"avoid_preferences": ["abc"] * 31}, ["avoid_preferences"], "too_long"),
        ({"avoid_preferences": ["a" * 201]}, ["avoid_preferences", 0], "string_too_long"),
        ({"special_instructions": "a" * 4001}, ["special_instructions"], "string_too_long"),
        ({"budget": 1000}, ["body"], "extra_forbidden"),
    ],
)
async def test_invalid_requirements_have_safe_field_errors(
    client: httpx.AsyncClient,
    options: dict[str, object],
    field: list[str | int],
    code: str,
) -> None:
    response = await client.post(PATH, json=MINIMAL | options)
    assert response.status_code == 422
    error = response.json()
    assert error["request_id"] == response.headers["X-Request-ID"]
    assert error["error"]["code"] == "validation_error"
    assert error["issues"][0]["field"] == field
    assert error["issues"][0]["code"] == code
    assert error["issues"][0]["message"]


async def test_missing_body_fields_and_malformed_json(client: httpx.AsyncClient) -> None:
    blank = await client.post(PATH, json={})
    assert blank.status_code == 422
    assert {issue["field"][0] for issue in blank.json()["issues"]} == set(MINIMAL)
    malformed = await client.post(
        PATH,
        content='{"private input":',
        headers={"Content-Type": "application/json"},
    )
    assert malformed.status_code == 422
    assert malformed.json()["issues"][0]["code"] == "json_invalid"
    assert "private input" not in malformed.text


async def test_private_inputs_are_not_in_errors_or_logs(
    client: httpx.AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smart_itinerary.requests")
    private = "private medical instruction"
    data = MINIMAL | {"special_instructions": private, private: private}
    response = await client.post(PATH, json=data)
    assert response.status_code == 422
    assert private not in response.text
    assert private not in caplog.text
    assert response.headers["X-Request-ID"] in caplog.text


async def test_oversized_request_has_structured_error(client: httpx.AsyncClient) -> None:
    response = await client.post(PATH, json=MINIMAL | {"special_instructions": "a" * 262144})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "http_413"
    assert response.json()["request_id"] == response.headers["X-Request-ID"]


async def test_openapi_documents_payload_examples_and_error_contract(
    client: httpx.AsyncClient,
) -> None:
    schema = (await client.get("/openapi.json")).json()
    operation = schema["paths"][PATH]["post"]
    examples = operation["requestBody"]["content"]["application/json"]["examples"]
    for example in examples.values():
        assert (await client.post(PATH, json=example["value"])).status_code == 200
    errors = operation["responses"]["422"]["content"]["application/json"]["schema"]
    assert errors["$ref"].endswith("/ValidationErrorResponse")
