"""Pure query fan-out for discovery. OWNER: Muhammad Huzaifa Yousaf.

Stage B deliberately has no database or worker dependencies. Callers inject
enabled keyword, city, and district records (normally loaded by another layer),
and this module expands them into provider-agnostic :class:`PlannedQuery`
objects. Cursor helpers make pagination resumable without fixing a worker
contract.

The module does not encode the country/niche matrix. :class:`DiscoveryScope`
only validates that a country and niche were supplied; the caller remains
responsible for enforcing the enabled matrix from ``country_niches``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .normalization import normalize_country_code, normalize_niche_code

if TYPE_CHECKING:
    from .schemas import DiscoveryQuery


GOOGLE_PLACES_RESULT_CEILING = 60
GOOGLE_PLACES_MAX_PAGE_SIZE = 20
SUPPORTED_LANGUAGES = ("en", "ar")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(str(value).split())
    return normalized or None


def _normalize_coordinates(
    lat: float | None, lng: float | None
) -> tuple[float | None, float | None]:
    if (lat is None) != (lng is None):
        raise ValueError("latitude and longitude must be provided together")
    if lat is None or lng is None:
        return None, None

    latitude = float(lat)
    longitude = float(lng)
    if not -90 <= latitude <= 90:
        raise ValueError("latitude must be between -90 and 90")
    if not -180 <= longitude <= 180:
        raise ValueError("longitude must be between -180 and 180")
    return latitude, longitude


@dataclass(frozen=True)
class DiscoveryScope:
    """The country/niche pair a discovery expansion applies to."""

    country: str
    niche: str

    def __post_init__(self) -> None:
        country = normalize_country_code(self.country)
        if country is None:
            raise ValueError("country must be a two-letter ISO code")

        niche = normalize_niche_code(self.niche)
        if niche is None:
            raise ValueError("niche must be an upper-case database code")

        object.__setattr__(self, "country", country)
        object.__setattr__(self, "niche", niche)


@dataclass(frozen=True)
class KeywordRecord:
    """Injected ``niche_keywords`` row."""

    niche: str
    language: str
    keyword: str
    applies_to_countries: Iterable[str] | None = None
    enabled: bool = True

    def __post_init__(self) -> None:
        niche = normalize_niche_code(self.niche)
        if niche is None:
            raise ValueError("keyword niche must be an upper-case database code")

        language = str(self.language).strip().lower()
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError("keyword language must be 'en' or 'ar'")

        keyword = _clean_text(self.keyword)
        if keyword is None:
            raise ValueError("keyword must not be empty")

        countries: tuple[str, ...] | None = None
        if self.applies_to_countries is not None:
            raw_countries = (
                (self.applies_to_countries,)
                if isinstance(self.applies_to_countries, str)
                else tuple(self.applies_to_countries)
            )
            normalized: list[str] = []
            seen: set[str] = set()
            for value in raw_countries:
                code = normalize_country_code(value)
                if code is None:
                    raise ValueError(
                        "applies_to_countries must contain ISO-3166 alpha-2 codes"
                    )
                if code not in seen:
                    seen.add(code)
                    normalized.append(code)
            countries = tuple(normalized)

        object.__setattr__(self, "niche", niche)
        object.__setattr__(self, "language", language)
        object.__setattr__(self, "keyword", keyword)
        object.__setattr__(self, "applies_to_countries", countries)


@dataclass(frozen=True)
class CityRecord:
    """Injected ``cities`` row used as a search location."""

    geoname_id: int
    country: str
    name: str
    lat: float | None = None
    lng: float | None = None
    population: int = 0

    def __post_init__(self) -> None:
        geoname_id = int(self.geoname_id)
        if geoname_id <= 0:
            raise ValueError("geoname_id must be positive")

        country = normalize_country_code(self.country)
        if country is None:
            raise ValueError("city country must be a two-letter ISO code")

        name = _clean_text(self.name)
        if name is None:
            raise ValueError("city name must not be empty")

        lat, lng = _normalize_coordinates(self.lat, self.lng)
        population = int(self.population)
        if population < 0:
            raise ValueError("population must not be negative")

        object.__setattr__(self, "geoname_id", geoname_id)
        object.__setattr__(self, "country", country)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "lat", lat)
        object.__setattr__(self, "lng", lng)
        object.__setattr__(self, "population", population)


@dataclass(frozen=True)
class DistrictRecord:
    """Injected ``city_districts`` row."""

    city_geoname_id: int
    name: str
    lat: float | None = None
    lng: float | None = None
    radius_km: float | None = None
    enabled: bool = True
    sort_order: int = 0

    def __post_init__(self) -> None:
        city_geoname_id = int(self.city_geoname_id)
        if city_geoname_id <= 0:
            raise ValueError("city_geoname_id must be positive")

        name = _clean_text(self.name)
        if name is None:
            raise ValueError("district name must not be empty")

        lat, lng = _normalize_coordinates(self.lat, self.lng)

        radius_km: float | None = None
        if self.radius_km is not None:
            radius_km = float(self.radius_km)
            if radius_km <= 0:
                raise ValueError("radius_km must be positive")
            if radius_km * 1000 > 50_000:
                raise ValueError("district radius cannot exceed the provider's 50 km limit")

        object.__setattr__(self, "city_geoname_id", city_geoname_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "lat", lat)
        object.__setattr__(self, "lng", lng)
        object.__setattr__(self, "radius_km", radius_km)
        object.__setattr__(self, "sort_order", int(self.sort_order))

    @property
    def radius_m(self) -> int | None:
        if self.radius_km is None:
            return None
        return int(round(self.radius_km * 1000))


@dataclass(frozen=True)
class GridSettings:
    """Settings for the fallback grid used when a city has no curated districts."""

    radius_km: float = 5.0
    tiles_per_axis: int = 3

    def __post_init__(self) -> None:
        radius_km = float(self.radius_km)
        if radius_km <= 0:
            raise ValueError("grid radius_km must be positive")
        if radius_km * 1000 > 50_000:
            raise ValueError("grid radius cannot exceed the provider's 50 km limit")

        tiles_per_axis = int(self.tiles_per_axis)
        if not 1 <= tiles_per_axis <= 9:
            raise ValueError("tiles_per_axis must be between 1 and 9")

        object.__setattr__(self, "radius_km", radius_km)
        object.__setattr__(self, "tiles_per_axis", tiles_per_axis)

    @property
    def radius_m(self) -> int:
        return int(round(self.radius_km * 1000))


@dataclass(frozen=True)
class GridTileRecord:
    """One fallback search tile centred on a city."""

    city_geoname_id: int
    row: int
    col: int
    lat: float
    lng: float
    radius_km: float

    def __post_init__(self) -> None:
        city_geoname_id = int(self.city_geoname_id)
        if city_geoname_id <= 0:
            raise ValueError("city_geoname_id must be positive")

        row = int(self.row)
        col = int(self.col)
        if row < 0 or col < 0:
            raise ValueError("grid row and col must not be negative")

        lat, lng = _normalize_coordinates(self.lat, self.lng)
        if lat is None or lng is None:
            raise ValueError("grid tiles require latitude and longitude")

        radius_km = float(self.radius_km)
        if radius_km <= 0:
            raise ValueError("radius_km must be positive")
        if radius_km * 1000 > 50_000:
            raise ValueError("grid radius cannot exceed the provider's 50 km limit")

        object.__setattr__(self, "city_geoname_id", city_geoname_id)
        object.__setattr__(self, "row", row)
        object.__setattr__(self, "col", col)
        object.__setattr__(self, "lat", lat)
        object.__setattr__(self, "lng", lng)
        object.__setattr__(self, "radius_km", radius_km)

    @property
    def radius_m(self) -> int:
        return int(round(self.radius_km * 1000))

    @property
    def key(self) -> str:
        return f"grid:{self.city_geoname_id}:{self.row}:{self.col}"


def grid_tiles_for_city(
    city: CityRecord,
    settings: GridSettings | None = None,
) -> tuple[GridTileRecord, ...]:
    """Return deterministic overlapping tiles centred around one city.

    Tiles are approximated in kilometres around the city centre. When the city
    has no coordinates, callers should use the existing city-level fallback.
    """

    settings = settings or GridSettings()
    if city.lat is None or city.lng is None:
        return ()

    half = (settings.tiles_per_axis - 1) / 2
    lat_scale = 111.32
    cos_lat = max(math.cos(math.radians(city.lat)), 0.01)
    lng_scale = lat_scale * cos_lat

    tiles: list[GridTileRecord] = []
    for row in range(settings.tiles_per_axis):
        north_km = (half - row) * settings.radius_km
        for col in range(settings.tiles_per_axis):
            east_km = (col - half) * settings.radius_km
            tiles.append(
                GridTileRecord(
                    city_geoname_id=city.geoname_id,
                    row=row,
                    col=col,
                    lat=city.lat + north_km / lat_scale,
                    lng=city.lng + east_km / lng_scale,
                    radius_km=settings.radius_km,
                )
            )
    return tuple(tiles)


@dataclass(frozen=True)
class FanoutSettings:
    """Limits and language order used when expanding queries."""

    page_size: int = GOOGLE_PLACES_MAX_PAGE_SIZE
    max_results_per_query: int = GOOGLE_PLACES_RESULT_CEILING
    max_queries: int | None = None
    languages: Iterable[str] = SUPPORTED_LANGUAGES

    def __post_init__(self) -> None:
        page_size = int(self.page_size)
        max_results = int(self.max_results_per_query)
        if not 1 <= page_size <= GOOGLE_PLACES_MAX_PAGE_SIZE:
            raise ValueError("page_size must be between 1 and 20")
        if not 1 <= max_results <= GOOGLE_PLACES_RESULT_CEILING:
            raise ValueError("max_results_per_query must be between 1 and 60")
        if page_size > max_results:
            raise ValueError("page_size must not exceed max_results_per_query")

        max_queries = self.max_queries
        if max_queries is not None:
            max_queries = int(max_queries)
            if max_queries < 0:
                raise ValueError("max_queries must not be negative")

        raw_languages = (
            (self.languages,) if isinstance(self.languages, str) else tuple(self.languages)
        )
        languages: list[str] = []
        seen: set[str] = set()
        for value in raw_languages:
            language = str(value).strip().lower()
            if language not in SUPPORTED_LANGUAGES:
                raise ValueError("languages must contain only 'en' and 'ar'")
            if language not in seen:
                seen.add(language)
                languages.append(language)
        if not languages:
            raise ValueError("at least one language is required")

        object.__setattr__(self, "page_size", page_size)
        object.__setattr__(self, "max_results_per_query", max_results)
        object.__setattr__(self, "max_queries", max_queries)
        object.__setattr__(self, "languages", tuple(languages))


@dataclass(frozen=True)
class PlannedQuery:
    """One provider query plus its limits, independent of the worker contract."""

    query_key: str
    text_query: str
    country: str
    niche: str
    language: str
    page_size: int
    max_results: int
    city: str | None = None
    city_geoname_id: int | None = None
    district: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    radius_m: int | None = None

    def to_discovery_query(self, request: PageRequest | None = None) -> "DiscoveryQuery":
        """Build the Stage A query object, optionally with cursor state applied."""

        from .schemas import DiscoveryQuery

        return DiscoveryQuery(
            text_query=self.text_query,
            country=self.country,
            niche=self.niche,
            city=self.city,
            city_geoname_id=self.city_geoname_id,
            district=self.district,
            language=self.language,
            region_code=self.country,
            latitude=self.latitude,
            longitude=self.longitude,
            radius_m=self.radius_m,
            page_size=self.page_size if request is None else request.page_size,
            max_results=self.max_results,
            page_token=None if request is None else request.page_token,
        )


@dataclass(frozen=True)
class PageRequest:
    """A single page request derived from a cursor."""

    page_token: str | None
    page_size: int

    def __post_init__(self) -> None:
        page_size = int(self.page_size)
        if not 1 <= page_size <= GOOGLE_PLACES_MAX_PAGE_SIZE:
            raise ValueError("page_size must be between 1 and 20")

        page_token = None if self.page_token is None else str(self.page_token).strip() or None
        object.__setattr__(self, "page_size", page_size)
        object.__setattr__(self, "page_token", page_token)


@dataclass(frozen=True)
class QueryCursor:
    """Serializable-in-principle pagination state for one :class:`PlannedQuery`."""

    query_key: str
    page_token: str | None = None
    pages_fetched: int = 0
    results_fetched: int = 0
    exhausted: bool = False

    def __post_init__(self) -> None:
        if not self.query_key:
            raise ValueError("query_key must not be empty")
        if self.pages_fetched < 0:
            raise ValueError("pages_fetched must not be negative")
        if self.results_fetched < 0:
            raise ValueError("results_fetched must not be negative")

        page_token = None if self.page_token is None else str(self.page_token).strip() or None
        if self.exhausted and page_token is not None:
            raise ValueError("an exhausted cursor cannot keep a page_token")
        object.__setattr__(self, "page_token", page_token)


@dataclass(frozen=True)
class _LocationTarget:
    city: CityRecord
    district: DistrictRecord | None
    grid_tile: GridTileRecord | None = None

    @property
    def text_location(self) -> str:
        if self.district is not None:
            return self.district.name
        return self.city.name

    @property
    def latitude(self) -> float | None:
        if self.district is not None and self.district.lat is not None:
            return self.district.lat
        if self.grid_tile is not None:
            return self.grid_tile.lat
        return self.city.lat

    @property
    def longitude(self) -> float | None:
        if self.district is not None and self.district.lng is not None:
            return self.district.lng
        if self.grid_tile is not None:
            return self.grid_tile.lng
        return self.city.lng

    @property
    def radius_m(self) -> int | None:
        if self.grid_tile is not None:
            return self.grid_tile.radius_m
        if self.district is None:
            return None
        return self.district.radius_m

    @property
    def key(self) -> str:
        if self.district is not None:
            return f"district:{self.city.geoname_id}:{self.district.name}"
        if self.grid_tile is not None:
            return self.grid_tile.key
        return f"city:{self.city.geoname_id}"


def _applies_to_country(keyword: KeywordRecord, country: str) -> bool:
    return (
        keyword.applies_to_countries is None
        or country in keyword.applies_to_countries
    )


def _location_targets(
    scope: DiscoveryScope,
    cities: Iterable[CityRecord],
    districts: Iterable[DistrictRecord],
    grid_tiles: Iterable[GridTileRecord] = (),
) -> Iterator[_LocationTarget]:
    districts_by_city: dict[int, list[DistrictRecord]] = {}
    for district in districts:
        if not district.enabled:
            continue
        districts_by_city.setdefault(district.city_geoname_id, []).append(district)

    tiles_by_city: dict[int, list[GridTileRecord]] = {}
    for tile in grid_tiles:
        tiles_by_city.setdefault(tile.city_geoname_id, []).append(tile)

    for city in cities:
        if city.country != scope.country:
            continue

        city_districts = sorted(
            districts_by_city.get(city.geoname_id, ()),
            key=lambda item: (item.sort_order, item.name.casefold(), item.name),
        )
        if city_districts:
            for district in city_districts:
                yield _LocationTarget(city=city, district=district)
            continue

        city_tiles = sorted(
            tiles_by_city.get(city.geoname_id, ()),
            key=lambda item: (item.row, item.col),
        )
        if city_tiles:
            for tile in city_tiles:
                yield _LocationTarget(city=city, district=None, grid_tile=tile)
            continue

        yield _LocationTarget(city=city, district=None)


def _build_text_query(keyword: str, location: str, language: str) -> str:
    if language == "ar":
        return f"{keyword} في {location}"
    return f"{keyword} in {location}"


def expand_queries(
    scope: DiscoveryScope,
    keywords: Iterable[KeywordRecord],
    cities: Iterable[CityRecord],
    districts: Iterable[DistrictRecord] = (),
    *,
    settings: FanoutSettings | None = None,
    grid_settings: GridSettings | None = None,
    grid_tiles: Iterable[GridTileRecord] = (),
) -> tuple[PlannedQuery, ...]:
    """Expand scope + injected records into deterministic provider queries.

    A city with enabled districts expands to one query per district. A city
    without enabled districts uses explicit ``grid_tiles`` when supplied, then
    generated ``grid_settings`` tiles, then the city-level fallback. Languages
    are visited in ``settings.languages`` order, then keywords in input order,
    then locations in city/district order.
    """

    settings = settings or FanoutSettings()
    if settings.max_queries == 0:
        return ()

    city_records = tuple(cities)
    district_records = tuple(districts)
    explicit_tiles = tuple(grid_tiles)
    generated_tiles: tuple[GridTileRecord, ...] = ()
    if grid_settings is not None:
        generated_tiles = tuple(
            tile
            for city in city_records
            for tile in grid_tiles_for_city(city, grid_settings)
        )

    keywords_by_language: dict[str, list[KeywordRecord]] = {
        language: [] for language in settings.languages
    }
    for keyword in keywords:
        if not keyword.enabled:
            continue
        if keyword.niche != scope.niche:
            continue
        if keyword.language not in keywords_by_language:
            continue
        if not _applies_to_country(keyword, scope.country):
            continue
        keywords_by_language[keyword.language].append(keyword)

    if not any(keywords_by_language.values()):
        return ()

    targets = tuple(
        _location_targets(
            scope,
            city_records,
            district_records,
            explicit_tiles + generated_tiles,
        )
    )
    if not targets:
        return ()

    queries: list[PlannedQuery] = []
    for language in settings.languages:
        for keyword in keywords_by_language[language]:
            for target in targets:
                queries.append(
                    PlannedQuery(
                        query_key=(
                            f"{scope.country}|{scope.niche}|{language}|"
                            f"{keyword.keyword}|{target.key}"
                        ),
                        text_query=_build_text_query(
                            keyword.keyword, target.text_location, language
                        ),
                        country=scope.country,
                        niche=scope.niche,
                        language=language,
                        page_size=settings.page_size,
                        max_results=settings.max_results_per_query,
                        city=target.city.name,
                        city_geoname_id=target.city.geoname_id,
                        district=target.district.name if target.district else None,
                        latitude=target.latitude,
                        longitude=target.longitude,
                        radius_m=target.radius_m,
                    )
                )
                if (
                    settings.max_queries is not None
                    and len(queries) >= settings.max_queries
                ):
                    return tuple(queries)

    return tuple(queries)


def start_cursor(planned: PlannedQuery) -> QueryCursor:
    """Create the initial cursor for a planned query."""

    return QueryCursor(query_key=planned.query_key)


def next_page_request(
    planned: PlannedQuery, cursor: QueryCursor
) -> PageRequest | None:
    """Return the next page request, or ``None`` when the query is done."""

    _require_same_query(planned, cursor)
    if cursor.exhausted or cursor.results_fetched >= planned.max_results:
        return None

    remaining = planned.max_results - cursor.results_fetched
    return PageRequest(
        page_token=cursor.page_token,
        page_size=min(planned.page_size, remaining),
    )


def advance_cursor(
    planned: PlannedQuery,
    cursor: QueryCursor,
    *,
    next_page_token: str | None,
    result_count: int,
) -> QueryCursor:
    """Apply one completed page to a cursor without persisting anything."""

    _require_same_query(planned, cursor)
    if cursor.exhausted:
        raise ValueError("cannot advance an exhausted cursor")

    result_count = int(result_count)
    if result_count < 0:
        raise ValueError("result_count must not be negative")

    results_fetched = min(
        planned.max_results, cursor.results_fetched + result_count
    )
    token = None if next_page_token is None else str(next_page_token).strip() or None
    exhausted = token is None or results_fetched >= planned.max_results

    return QueryCursor(
        query_key=cursor.query_key,
        page_token=None if exhausted else token,
        pages_fetched=cursor.pages_fetched + 1,
        results_fetched=results_fetched,
        exhausted=exhausted,
    )


def _require_same_query(planned: PlannedQuery, cursor: QueryCursor) -> None:
    if planned.query_key != cursor.query_key:
        raise ValueError("cursor does not belong to the planned query")
