import asyncio
import logging
import re
import time
from collections import OrderedDict
from collections.abc import Mapping
from unicodedata import category, normalize
from urllib.parse import urlparse

import httpx

from app.images.schemas import GalleryImage, ImageStatus, RetrievedImage
from app.itinerary.schemas import Destination, ItineraryResult

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "SmartItinerary/0.1 (https://github.com/saxamkeshvani123456-maker/Smart-itinerary)"
logger = logging.getLogger(__name__)
MAX_CANDIDATES = 10
Candidate = tuple[float, GalleryImage, str, frozenset[str]]
CACHE_TTL_SECONDS = 900
CACHE_MAX_ENTRIES = 256


class _MediaWikiAPIError(ValueError):
    pass


def _fold(value: str) -> str:
    decomposed = normalize("NFKD", value)
    return normalize("NFC", "".join(ch for ch in decomposed if category(ch) != "Mn"))


def _words(value: str) -> set[str]:
    folded = _fold(value)
    return {word.casefold() for word in re.findall(r"[^\W_]+", folded) if len(word) > 1}


def _name_matches_words(attraction: str, words: set[str]) -> bool:
    target = _words(attraction)
    if target and (target <= words or len(target & words) / len(target) >= 0.75):
        return True
    compact = re.sub(r"[^\w]+", "", _fold(attraction)).casefold()
    return len(compact) >= 4 and compact in words


def _safe_text(value: object, limit: int = 500) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    return " ".join(cleaned.split())[:limit] or None


def _safe_url(value: object, hosts: tuple[str, ...]) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if (
        parsed.scheme != "https"
        or parsed.hostname is None
        or not any(
            parsed.hostname == host or parsed.hostname.endswith("." + host) for host in hosts
        )
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    return value


def _plain(value: object) -> str | None:
    text = _safe_text(value)
    if text is None:
        return None
    return re.sub(r"<[^>]*>", "", text)


class ImageRetrievalService:
    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        concurrency: int = 4,
        timeout_seconds: float = 8,
        cache_ttl_seconds: int = CACHE_TTL_SECONDS,
    ) -> None:
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        self._client.headers["User-Agent"] = USER_AGENT
        self._client.headers.setdefault("Accept", "application/json")
        self._owns_client = client is None
        self._semaphore = asyncio.Semaphore(concurrency)
        self._timeout = timeout_seconds
        self._cache_ttl = cache_ttl_seconds
        self._cache: OrderedDict[str, tuple[float, RetrievedImage]] = OrderedDict()
        self._pending: dict[str, asyncio.Task[RetrievedImage]] = {}
        self._waiters: dict[asyncio.Task[RetrievedImage], int] = {}
        self._lock = asyncio.Lock()

    async def aclose(self) -> None:
        async with self._lock:
            tasks = list(self._pending.values())
            for task in tasks:
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._owns_client:
            await self._client.aclose()

    async def retrieve_itinerary(
        self, itinerary: ItineraryResult, *, images_per_site: int = 4
    ) -> list[RetrievedImage]:
        attractions = [
            item for item in itinerary.destinations if item.destination_type == "attraction"
        ]
        return list(
            await asyncio.gather(
                *(self.retrieve(item, images_per_site=images_per_site) for item in attractions)
            )
        )

    async def retrieve(
        self, destination: Destination, *, images_per_site: int = 4
    ) -> RetrievedImage:
        key = _cache_key(destination, images_per_site)
        async with self._lock:
            now = time.monotonic()
            cached = self._cache.get(key)
            if cached is not None and cached[0] > now:
                self._cache.move_to_end(key)
                return cached[1].model_copy(
                    update={"destination_id": destination.destination_id}, deep=True
                )
            if cached is not None:
                del self._cache[key]
            task = self._pending.get(key)
            if task is None:
                task = asyncio.create_task(self._load_and_cache(key, destination, images_per_site))
                self._pending[key] = task
            self._waiters[task] = self._waiters.get(task, 0) + 1
        try:
            result = await asyncio.shield(task)
        finally:
            await self._release(key, task)
        return result.model_copy(update={"destination_id": destination.destination_id}, deep=True)

    async def _release(self, key: str, task: asyncio.Task[RetrievedImage]) -> None:
        cancel = False
        async with self._lock:
            remaining = self._waiters[task] - 1
            if remaining:
                self._waiters[task] = remaining
            else:
                del self._waiters[task]
                if self._pending.get(key) is task and not task.done():
                    del self._pending[key]
                    cancel = task.cancel()
        if cancel:
            await asyncio.gather(task, return_exceptions=True)

    async def _load_and_cache(
        self, key: str, destination: Destination, images_per_site: int
    ) -> RetrievedImage:
        task = asyncio.current_task()
        try:
            result, failed = await self._retrieve(destination, images_per_site)
            if not failed:
                async with self._lock:
                    self._cache[key] = (
                        time.monotonic() + self._cache_ttl,
                        result.model_copy(deep=True),
                    )
                    self._cache.move_to_end(key)
                    while len(self._cache) > CACHE_MAX_ENTRIES:
                        self._cache.popitem(last=False)
            return result
        finally:
            async with self._lock:
                if self._pending.get(key) is task:
                    del self._pending[key]

    async def _retrieve(self, destination: Destination, count: int) -> tuple[RetrievedImage, bool]:
        if destination.image_search is None:
            return _result(destination.destination_id, "missing"), False
        failed = False
        try:
            commons = await self._commons(destination.image_search.query, destination, count)
        except (httpx.HTTPError, TimeoutError, ValueError) as exc:
            logger.warning("Commons search failed (%s)", type(exc).__name__)
            commons = []
            failed = True
        gallery = _merge_images(commons, [], count)
        fallback: list[Candidate] = []
        if len(gallery) < count:
            try:
                # Keep a usable Commons gallery if supplemental discovery is slow.
                if gallery:
                    async with asyncio.timeout(self._timeout):
                        fallback, batch_failed = await self._wikipedia(destination, count)
                else:
                    fallback, batch_failed = await self._wikipedia(destination, count)
                failed |= batch_failed
                gallery = _merge_images(commons, fallback, count)
            except (httpx.HTTPError, TimeoutError, ValueError) as exc:
                logger.warning("Wikipedia discovery failed (%s)", type(exc).__name__)
                failed = True
        if len(gallery) < count and destination.image_search.region:
            relaxed_parts = [
                destination.image_search.attraction_name,
                destination.image_search.city,
                destination.image_search.country,
            ]
            relaxed_query = " ".join(dict.fromkeys(part for part in relaxed_parts if part))
            if relaxed_query and relaxed_query != destination.image_search.query:
                try:
                    extra_commons = await self._commons(relaxed_query, destination, count)
                    gallery = _merge_images([*commons, *extra_commons], fallback, count)
                except (httpx.HTTPError, TimeoutError, ValueError) as exc:
                    logger.warning("Relaxed Commons search failed (%s)", type(exc).__name__)
        if gallery:
            return _gallery_result(destination.destination_id, gallery), failed
        return _result(destination.destination_id, "unavailable" if failed else "missing"), failed

    async def _get_json(self, url: str, params: Mapping[str, str | int]) -> dict[str, object]:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                async with self._semaphore:
                    response = await self._client.get(url, params=params, timeout=self._timeout)
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt == 0:
                        await asyncio.sleep(_retry_delay(response.headers.get("Retry-After")))
                        continue
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ValueError("Invalid provider response")
                if isinstance(payload.get("error"), dict):
                    raise _MediaWikiAPIError
                return payload
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500 and exc.response.status_code != 429:
                    raise
                last_error = exc
                if attempt:
                    raise
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt:
                    raise
        if last_error is not None:
            raise last_error
        raise ValueError("Invalid provider response")

    async def _commons(self, query: str, destination: Destination, count: int) -> list[Candidate]:
        payload = await self._get_json(
            COMMONS_API,
            {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrsearch": f"filetype:bitmap {query}",
                "gsrnamespace": 6,
                "gsrlimit": max(MAX_CANDIDATES, count * 4),
                "prop": "imageinfo",
                "iiprop": "url|size|extmetadata|sha1|mime",
                "iiurlwidth": 640,
            },
        )
        pages = _pages(payload)
        candidates = [candidate for page in pages if (candidate := _candidate(page, destination))]
        return candidates

    async def _wikipedia(
        self, destination: Destination, count: int
    ) -> tuple[list[Candidate], bool]:
        assert destination.image_search is not None
        attraction = destination.recognized_name or destination.image_search.attraction_name
        search = await self._get_json(
            WIKIPEDIA_API,
            {
                "action": "query",
                "format": "json",
                "titles": attraction,
                "prop": "pageimages|info|extracts|images",
                "imlimit": max(count * 4, 10),
                "piprop": "name|thumbnail|original",
                "pithumbsize": 640,
                "inprop": "url",
                "exintro": 1,
                "explaintext": 1,
                "redirects": 1,
            },
        )
        output = []
        failed = False
        for page in _pages(search)[:1]:
            title = page.get("title")
            source = _safe_url(page.get("fullurl"), ("wikipedia.org",))
            if not isinstance(title, str) or not source:
                continue
            extract = _plain(page.get("extract")) or ""
            score = _relevance(_words(f"{title} {extract}"), destination)
            if not score:
                continue
            primary = page.get("pageimage")
            primary_title = _file_title(primary)
            rows = page.get("images")
            extra_titles = (
                [_file_title(row.get("title")) for row in rows if isinstance(row, dict)]
                if isinstance(rows, list)
                else []
            )
            titles = list(
                dict.fromkeys(item for item in [primary_title, *extra_titles] if item is not None)
            )[: count * 4]
            for offset in range(0, len(titles), 12):
                try:
                    infos = await self._commons_file_infos(titles[offset : offset + 12])
                except (httpx.HTTPError, TimeoutError, ValueError) as exc:
                    logger.warning("Commons file lookup failed (%s)", type(exc).__name__)
                    failed = True
                    continue
                for requested, info in infos.items():
                    is_primary = primary_title is not None and (
                        _file_key(requested) == _file_key(primary_title)
                    )
                    # A verified Wikipedia article establishes location; allow embedded gallery
                    # photos whose title overlaps the attraction name without repeating the city.
                    target_words = _words(attraction)
                    file_words = _words(requested.replace("_", " "))
                    name_overlap = _name_matches_words(attraction, file_words) or bool(
                        target_words and (target_words & file_words)
                    )
                    candidate = _candidate(
                        info,
                        destination,
                        provider="wikipedia",
                        article=source if is_primary else None,
                        article_score=score
                        if is_primary
                        else (score * 0.85 if name_overlap else 0),
                    )
                    if candidate:
                        output.append(candidate)
        return output, failed

    async def _commons_file_infos(self, titles: list[str]) -> dict[str, dict[str, object]]:
        payload = await self._get_json(
            COMMONS_API,
            {
                "action": "query",
                "format": "json",
                "titles": "|".join(titles),
                "redirects": 1,
                "prop": "imageinfo",
                "iiprop": "url|size|extmetadata|sha1|mime",
                "iiurlwidth": 640,
            },
        )
        pages = _pages(payload)
        aliases = {_file_key(title): title for title in titles}
        query = payload.get("query")
        if isinstance(query, dict):
            for field in ("normalized", "redirects"):
                rows = query.get(field)
                if isinstance(rows, list):
                    for row in rows:
                        if isinstance(row, dict):
                            original, target = row.get("from"), row.get("to")
                            if isinstance(original, str) and isinstance(target, str):
                                if requested := aliases.get(_file_key(original)):
                                    aliases[_file_key(target)] = requested
        result = {}
        for page in pages:
            title = page.get("title")
            if isinstance(title, str) and (requested := aliases.get(_file_key(title))):
                result[requested] = page
        return result


def _file_key(title: str) -> str:
    return " ".join(title.replace("_", " ").split()).casefold()


def _file_title(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip() or re.search(r"[|#\x00-\x1f]", value):
        return None
    title = value if value.casefold().startswith("file:") else f"File:{value}"
    return title if re.search(r"\.(jpe?g|png|webp|tiff?)$", title, re.I) else None


def _pages(payload: dict[str, object]) -> list[dict[str, object]]:
    query = payload.get("query")
    if not isinstance(query, dict):
        return []
    pages = query.get("pages")
    if isinstance(pages, dict):
        return [value for value in pages.values() if isinstance(value, dict)]
    return []


def _retry_delay(value: str | None) -> float:
    try:
        seconds = float(value) if value is not None else 0.2
    except ValueError:
        seconds = 0.2
    return min(max(seconds, 0.0), 1.0)


def _cache_key(destination: Destination, count: int) -> str:
    hint = destination.image_search
    return "|".join(
        (
            (destination.city or "").casefold(),
            (destination.region or "").casefold(),
            (destination.country or "").casefold(),
            (destination.recognized_name or "").casefold(),
            hint.query.casefold() if hint else "",
            str(count),
        )
    )


def _relevance(words: set[str], destination: Destination) -> float:
    name = destination.recognized_name or (
        destination.image_search.attraction_name if destination.image_search else ""
    )
    if not _name_matches_words(name, words):
        return 0.0
    geo = _words(
        " ".join(
            item for item in (destination.city, destination.region, destination.country) if item
        )
    )
    location = _words(" ".join(item for item in (destination.city, destination.region) if item))
    overlap = len(geo & words)
    if location and not (location & words):
        return 0.0
    return 0.65 + (0.35 * overlap / len(geo) if geo else 0)


def _candidate(
    page: dict[str, object],
    destination: Destination,
    *,
    provider: str = "wikimedia_commons",
    article: str | None = None,
    article_score: float = 0,
) -> Candidate | None:
    title = page.get("title")
    info_rows = page.get("imageinfo")
    if (
        not isinstance(title, str)
        or not isinstance(info_rows, list)
        or not info_rows
        or not isinstance(info_rows[0], dict)
    ):
        return None
    info = info_rows[0]
    metadata = info.get("extmetadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    description = (
        _plain(metadata.get("ImageDescription", {}).get("value"))
        if isinstance(metadata.get("ImageDescription"), dict)
        else None
    )
    if not _file_title(title) or re.search(
        r"\b(map|logo|icon|diagram|flag|floor plan|coat of arms)\b", title.replace("_", " "), re.I
    ):
        return None
    words = _words(f"{title} {description or ''}")
    mime = info.get("mime")
    if mime is not None and mime not in ("image/jpeg", "image/png", "image/webp", "image/tiff"):
        return None
    score = _relevance(words, destination) or article_score
    image = _image_from_info(info, provider, article, title)
    if image is None or not score:
        return None
    if image.width and image.height:
        if image.width < 320 or image.height < 200:
            return None
        score += min(image.width * image.height, 4_000_000) / 4_000_000 * 0.05
    sha1 = info.get("sha1")
    views = words & {"interior", "exterior", "aerial", "courtyard", "detail", "facade", "entrance"}
    return score, image, sha1.casefold() if isinstance(sha1, str) else "", frozenset(views)


def _image_from_info(
    info: dict[str, object],
    provider: str,
    source_page: str | None,
    title: str | None = None,
) -> GalleryImage | None:
    infos = info.get("imageinfo")
    if isinstance(infos, list) and infos and isinstance(infos[0], dict):
        info = infos[0]
    metadata = info.get("extmetadata")
    metadata = metadata if isinstance(metadata, dict) else {}

    def meta(key: str) -> object:
        value = metadata.get(key)
        if isinstance(value, dict):
            return value.get("value")
        return None

    file_page = _safe_url(info.get("descriptionurl"), ("commons.wikimedia.org",))
    image_url = _safe_url(info.get("url"), ("wikimedia.org",))
    thumb_url = (
        _safe_url(info.get("thumburl"), ("wikimedia.org", "thumb.wikimedia.org")) or image_url
    )
    page_url = source_page or file_page
    license_name = _plain(meta("LicenseShortName"))
    license_url = _safe_url(meta("LicenseUrl"), ("creativecommons.org", "gnu.org", "wikimedia.org"))
    if not (image_url and thumb_url and page_url and file_page and license_name and license_url):
        return None
    author = _plain(meta("Artist")) or "Author not provided"
    credit = _plain(meta("Credit"))
    cleaned_author = author.rstrip(" .")
    cleaned_credit = (credit or "").strip(" .")
    if cleaned_credit and cleaned_credit.casefold() != cleaned_author.casefold():
        attribution = _safe_text(f"{cleaned_author}. {cleaned_credit}")
    else:
        attribution = _safe_text(author)
    return GalleryImage(
        file_page=file_page,
        image_url=image_url,
        thumbnail_url=thumb_url,
        provider=provider,
        image_title=_safe_text(title or info.get("canonicaltitle") or info.get("title")),
        author=author,
        attribution=attribution,
        license_name=license_name,
        license_url=license_url,
        source_page=page_url,
        width=info.get("width") if isinstance(info.get("width"), int) else None,
        height=info.get("height") if isinstance(info.get("height"), int) else None,
    )


def _merge_images(
    commons: list[Candidate],
    wikipedia: list[Candidate],
    count: int,
) -> list[GalleryImage]:
    selected: list[GalleryImage] = []
    seen: set[str] = set()
    perspectives: set[str] = set()
    remaining = sorted([*commons, *wikipedia], key=lambda item: -item[0])
    while remaining and len(selected) < count:
        index = max(
            range(len(remaining)),
            key=lambda i: (
                remaining[i][0] + (0.04 if selected and remaining[i][3] - perspectives else 0)
            ),
        )
        _, image, sha1, views = remaining.pop(index)
        identities = {f"title:{_file_key(image.image_title or '')}", f"url:{image.image_url}"}
        if sha1:
            identities.add(f"sha1:{sha1}")
        if identities & seen:
            continue
        seen.update(identities)
        perspectives.update(views)
        selected.append(image)
    return selected


def _gallery_result(destination_id: str, gallery: list[GalleryImage]) -> RetrievedImage:
    return RetrievedImage(
        destination_id=destination_id,
        status="found",
        **gallery[0].model_dump(),
        gallery=gallery,
    )


def _result(destination_id: str, status: ImageStatus) -> RetrievedImage:
    return RetrievedImage(destination_id=destination_id, status=status)
