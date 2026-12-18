import asyncio
import json
from typing import Any

import httpx
import pytest

from app.images.service import COMMONS_API, WIKIPEDIA_API, ImageRetrievalService
from app.itinerary.evaluation_cases import CASES, fixture_itinerary
from app.itinerary.schemas import Destination

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _destination() -> Destination:
    itinerary = fixture_itinerary(
        next(case for case in CASES if case.name == "mandatory-attraction")
    )
    return next(item for item in itinerary.destinations if item.destination_type == "attraction")


def _metadata(value: str) -> dict[str, str]:
    return {"value": value}


def _commons_page(
    title: str = "File:Amber Fort Jaipur Rajasthan.jpg",
    *,
    description: str = "Amber Fort in Jaipur Rajasthan India",
    width: int = 1600,
    height: int = 900,
) -> dict[str, Any]:
    return {
        "title": title,
        "imageinfo": [
            {
                "url": "https://upload.wikimedia.org/amber.jpg",
                "thumburl": "https://upload.wikimedia.org/amber-640.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Amber_Fort.jpg",
                "width": width,
                "height": height,
                "extmetadata": {
                    "ImageDescription": _metadata(description),
                    "Artist": _metadata("<b>Example Photographer</b>"),
                    "Credit": _metadata("Collection ABC"),
                    "LicenseShortName": _metadata("CC BY-SA 4.0"),
                    "LicenseUrl": _metadata("https://creativecommons.org/licenses/by-sa/4.0/"),
                },
            }
        ],
    }


def _commons_response(*pages: dict[str, Any]) -> dict[str, Any]:
    return {"query": {"pages": {str(i): page for i, page in enumerate(pages, 1)}}} if pages else {}


def _service(handler: Any, **kwargs: Any) -> ImageRetrievalService:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ImageRetrievalService(client, **kwargs)


async def test_commons_retrieval_returns_licensed_attributed_image() -> None:
    seen_user_agent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_user_agent.append(request.headers["user-agent"])
        return httpx.Response(200, json=_commons_response(_commons_page()))

    service = _service(handler)
    result = await service.retrieve(_destination())
    await service.aclose()

    assert result.status == "found"
    assert result.provider == "wikimedia_commons"
    assert str(result.image_url) == "https://upload.wikimedia.org/amber.jpg"
    assert result.width == 1600 and result.height == 900
    assert result.license_name == "CC BY-SA 4.0"
    assert result.author == "Example Photographer"
    assert result.attribution == "Example Photographer. Collection ABC"
    assert (
        seen_user_agent
        and "https://github.com/saxamkeshvani123456-maker/Smart-itinerary" in seen_user_agent[0]
    )


async def test_wikipedia_discovery_fallback_uses_commons_license_metadata() -> None:
    wikipedia_page = {
        "title": "Amber Fort",
        "extract": "Amber Fort is a palace in Jaipur, Rajasthan, India.",
        "pageimage": "Amber_Fort.jpg",
        "fullurl": "https://en.wikipedia.org/wiki/Amber_Fort",
        "thumbnail": {"source": "https://upload.wikimedia.org/amber-640.jpg"},
        "original": {"source": "https://upload.wikimedia.org/amber.jpg"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(COMMONS_API) and request.url.params.get("generator"):
            return httpx.Response(200, json={})
        if str(request.url).startswith(WIKIPEDIA_API):
            return httpx.Response(200, json={"query": {"pages": {"1": wikipedia_page}}})
        return httpx.Response(200, json=_commons_response(_commons_page("File:Amber Fort.jpg")))

    service = _service(handler)
    result = await service.retrieve(_destination())
    await service.aclose()

    assert result.status == "found"
    assert result.provider == "wikipedia"
    assert str(result.source_page) == "https://en.wikipedia.org/wiki/Amber_Fort"
    assert result.license_name == "CC BY-SA 4.0"
    assert str(result.thumbnail_url) == "https://upload.wikimedia.org/amber-640.jpg"


async def test_commons_json_error_triggers_direct_wikipedia_and_file_lookup() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "commons.wikimedia.org" and "generator" in request.url.params:
            return httpx.Response(200, json={"error": {"code": "cirrussearch-too-busy-error"}})
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "42": {
                                "title": "Amber Fort",
                                "fullurl": "https://en.wikipedia.org/wiki/Amber_Fort",
                                "extract": "Amber Fort in Jaipur, Rajasthan, India.",
                                "pageimage": "Amer_Fort.jpg",
                                "images": [{"title": "File:Amber Fort Jaipur courtyard.jpg"}],
                                "thumbnail": {
                                    "source": "https://thumb.wikimedia.org/thumb/abc/640px-Amer.jpg"
                                },
                            }
                        }
                    }
                },
            )
        primary = _commons_page("File:Amer Fort.jpg")
        extra = _commons_page("File:Amber Fort Jaipur courtyard.jpg", width=1000)
        extra["imageinfo"][0]["url"] = "https://upload.wikimedia.org/courtyard.jpg"
        return httpx.Response(200, json=_commons_response(primary, extra))

    service = _service(handler)
    result = await service.retrieve(_destination())
    await service.aclose()

    wiki_params = next(req.url.params for req in requests if req.url.host == "en.wikipedia.org")
    file_params = next(
        req.url.params
        for req in requests
        if req.url.host == "commons.wikimedia.org" and "titles" in req.url.params
    )
    assert wiki_params.get("titles") == "Amber Fort"
    assert wiki_params.get("redirects") == "1"
    assert wiki_params.get("prop") == "pageimages|info|extracts|images"
    assert wiki_params.get("piprop") == "name|thumbnail|original"
    assert file_params.get("titles") == "File:Amer_Fort.jpg|File:Amber Fort Jaipur courtyard.jpg"
    assert len(result.gallery) == 2
    assert all(image.file_page for image in result.gallery)
    assert result.status == "found"
    assert result.provider == "wikipedia"
    assert result.license_name == "CC BY-SA 4.0"


async def test_geographic_mismatch_and_duplicate_files() -> None:
    mismatched = _service(
        lambda request: httpx.Response(
            200,
            json=(
                _commons_response(
                    _commons_page(
                        title="File:Amber Fort Delhi.jpg",
                        description="Amber Fort in Delhi India",
                    )
                )
                if request.url.params.get("generator")
                else {"query": {"pages": {"1": {"title": "Unrelated"}}}}
            ),
        )
    )
    wrong = await mismatched.retrieve(_destination())
    await mismatched.aclose()
    assert wrong.status == "missing"

    def ambiguous_handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("generator"):
            return httpx.Response(
                200,
                json=_commons_response(
                    _commons_page("File:Amber Fort Jaipur one.jpg"),
                    _commons_page("File:Amber Fort Jaipur two.jpg"),
                ),
            )
        return httpx.Response(200, json={"query": {"pages": {"1": {"title": "Unrelated"}}}})

    ambiguous_service = _service(ambiguous_handler)
    ambiguous = await ambiguous_service.retrieve(_destination())
    await ambiguous_service.aclose()
    assert ambiguous.status == "found"
    assert len(ambiguous.gallery) == 1


async def test_cache_prevents_duplicate_provider_requests() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_commons_response(_commons_page()))

    service = _service(handler)
    first, second = await asyncio.gather(
        service.retrieve(_destination(), images_per_site=1),
        service.retrieve(_destination(), images_per_site=1),
    )
    third = await service.retrieve(_destination(), images_per_site=1)
    await service.aclose()

    assert calls == 1
    assert first == second == third


async def test_concurrency_is_bounded_for_multiple_attractions() -> None:
    itinerary = fixture_itinerary(
        next(case for case in CASES if case.name == "same-city-attractions")
    )
    active = maximum = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(200, json=_commons_response(_commons_page()))

    service = _service(handler, concurrency=1)
    results = await service.retrieve_itinerary(itinerary)
    await service.aclose()

    assert len(results) == 2
    assert maximum == 1


async def test_timeout_and_provider_outage_return_unavailable() -> None:
    def timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("test timeout")

    timed = _service(timeout)
    timeout_result = await timed.retrieve(_destination())
    await timed.aclose()
    assert timeout_result.status == "unavailable"

    failed = _service(lambda _request: httpx.Response(503))
    failure_result = await failed.retrieve(_destination())
    await failed.aclose()
    assert failure_result.status == "unavailable"


async def test_no_image_hint_returns_missing_without_network() -> None:
    destination = _destination().model_copy(update={"image_search": None})
    service = _service(lambda _request: pytest.fail("unexpected external request"))
    result = await service.retrieve(destination)
    await service.aclose()
    assert result.status == "missing"


async def test_typed_endpoint_accepts_existing_itinerary_without_gemini() -> None:
    from app.core.config import Settings
    from app.images.service import ImageRetrievalService
    from app.main import create_app

    itinerary = fixture_itinerary(
        next(case for case in CASES if case.name == "mandatory-attraction")
    )
    service = _service(
        lambda _request: httpx.Response(200, json=_commons_response(_commons_page()))
    )
    app = create_app(Settings())
    async with app.router.lifespan_context(app):
        original: ImageRetrievalService = app.state.image_service
        app.state.image_service = service
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/itineraries/images",
                json={"itinerary": json.loads(itinerary.model_dump_json())},
            )
        await service.aclose()
        app.state.image_service = original

    assert response.status_code == 200
    assert response.json()["images"][0]["status"] == "found"
    assert (
        response.json()["images"][0]["destination_id"] == itinerary.destinations[0].destination_id
    )


async def test_gallery_ranks_cover_deduplicates_hashes_and_keeps_per_file_licenses() -> None:
    pages = []
    for index, view in enumerate(("exterior", "duplicate", "interior", "detail", "aerial", "map")):
        page = _commons_page(f"File:Amber Fort Jaipur {view}.jpg", width=2400 - index * 200)
        info = page["imageinfo"][0]
        info.update(url=f"https://upload.wikimedia.org/{view}.jpg", sha1=str(max(1, index)))
        info["extmetadata"]["Artist"] = _metadata(f"Photographer {index}")
        pages.append(page)
    pages[2]["imageinfo"][0]["extmetadata"]["LicenseShortName"] = _metadata("CC BY 4.0")
    pages[2]["imageinfo"][0]["extmetadata"]["LicenseUrl"] = _metadata(
        "https://creativecommons.org/licenses/by/4.0/"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "commons.wikimedia.org"
        return httpx.Response(200, json=_commons_response(*pages))

    service = _service(handler)
    result = await service.retrieve(_destination())
    assert len(result.gallery) == 4
    assert result.image_url == result.gallery[0].image_url
    assert result.author == "Photographer 0"
    assert {image.author for image in result.gallery} == {
        "Photographer 0",
        "Photographer 2",
        "Photographer 3",
        "Photographer 4",
    }
    assert {image.license_name for image in result.gallery} == {"CC BY-SA 4.0", "CC BY 4.0"}
    single = await service.retrieve(_destination(), images_per_site=1)
    assert len(single.gallery) == 1


async def test_gallery_keeps_partial_result_without_caching_temporary_failure() -> None:
    fallback_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal fallback_calls
        if request.url.host == "en.wikipedia.org":
            fallback_calls += 1
            return httpx.Response(200, json={"error": {"code": "maxlag"}})
        return httpx.Response(200, json=_commons_response(_commons_page()))

    service = _service(handler)
    for _ in range(2):
        result = await service.retrieve(_destination())
        assert result.status == "found"
        assert len(result.gallery) == 1
    assert fallback_calls == 2


async def test_wikimedia_filename_and_attribution_punctuation() -> None:
    page = _commons_page("File:Amber_Fort_Jaipur.jpg", description="")
    metadata = page["imageinfo"][0]["extmetadata"]
    metadata["Artist"] = _metadata("Example Photographer.")
    metadata["Credit"] = _metadata(". Collection ABC")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=_commons_response(page))
        )
    ) as http:
        service = ImageRetrievalService(http)
        result = await service.retrieve(_destination(), images_per_site=1)
    assert result.status == "found"
    assert result.author == "Example Photographer."
    assert result.attribution == "Example Photographer. Collection ABC"
    assert result.license_url is not None and result.file_page is not None


async def test_first_commons_searches_are_prioritized_over_gallery_expansion() -> None:
    itinerary = fixture_itinerary(
        next(case for case in CASES if case.name == "same-city-attractions")
    )
    searches: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        searches.append("commons" if request.url.params.get("generator") else "fallback")
        await asyncio.sleep(0.001)
        return httpx.Response(200, json=_commons_response(_commons_page()))

    service = _service(handler, concurrency=1)
    await service.retrieve_itinerary(itinerary)
    await service.aclose()
    assert searches[:2] == ["commons", "commons"]


async def test_slow_supplemental_lookup_preserves_commons_photo() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "en.wikipedia.org":
            await asyncio.sleep(1)
        return httpx.Response(200, json=_commons_response(_commons_page()))

    service = _service(handler, timeout_seconds=0.02)
    result = await service.retrieve(_destination())
    await service.aclose()
    assert result.status == "found"
    assert len(result.gallery) == 1


async def test_diacritics_and_region_relaxed_commons_expand_without_city_mismatch() -> None:
    base_dest = _destination()
    assert base_dest.image_search is not None
    destination = base_dest.model_copy(
        update={
            "destination_id": "sensoji",
            "recognized_name": "Sensō-ji",
            "city": "Tokyo",
            "region": "Tokyo Metropolis",
            "country": "Japan",
            "image_search": base_dest.image_search.model_copy(
                update={
                    "attraction_name": "Sensō-ji",
                    "city": "Tokyo",
                    "region": "Tokyo Metropolis",
                    "country": "Japan",
                    "query": "Sensō-ji Tokyo Tokyo Metropolis Japan",
                }
            ),
        }
    )
    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "commons.wikimedia.org" and "generator" in request.url.params:
            query = str(request.url.params.get("gsrsearch", ""))
            seen_queries.append(query)
            if "Tokyo Metropolis" in query:
                return httpx.Response(200, json={"query": {"pages": {}}})
            asakusa = _commons_page(
                "File:Senso-ji Temple Asakusa Tokyo.jpg",
                description="Sensoji Temple in Tokyo, Japan",
            )
            asakusa["imageinfo"][0]["url"] = "https://upload.wikimedia.org/asakusa.jpg"
            asakusa["imageinfo"][0]["sha1"] = "a"
            return httpx.Response(
                200,
                json=_commons_response(
                    asakusa,
                    _commons_page(
                        "File:Senso-ji Wrong City Osaka.jpg",
                        description="Listed as Osaka only",
                    ),
                ),
            )
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": {
                                "title": "Senso-ji",
                                "fullurl": "https://en.wikipedia.org/wiki/Sens%C5%8D-ji",
                                "extract": "Senso-ji is a historic temple in Tokyo, Japan.",
                                "pageimage": "Sensoji_Main_Hall.jpg",
                                "images": [{"title": "File:Sensoji Kaminarimon Lantern.jpg"}],
                            }
                        }
                    }
                },
            )
        primary = _commons_page("File:Sensoji Main Hall.jpg", description="Main hall Tokyo")
        primary["imageinfo"][0]["url"] = "https://upload.wikimedia.org/main-hall.jpg"
        primary["imageinfo"][0]["sha1"] = "p"
        extra = _commons_page(
            "File:Sensoji Kaminarimon Lantern.jpg",
            description="Kaminarimon gate",
        )
        extra["imageinfo"][0]["sha1"] = "e"
        extra["imageinfo"][0]["url"] = "https://upload.wikimedia.org/lantern.jpg"
        return httpx.Response(200, json=_commons_response(primary, extra))

    service = _service(handler)
    result = await service.retrieve(destination, images_per_site=8)
    await service.aclose()
    assert result.status == "found"
    assert len(result.gallery) == 3
    assert any("Kaminarimon" in (img.image_title or "") for img in result.gallery)
    assert any("Tokyo Metropolis" not in q for q in seen_queries)
