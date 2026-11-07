"""Unit tests for pure discovery fan-out. OWNER: Huzaifa."""

from __future__ import annotations

import pytest

from app.modules.discovery.fanout import (
    CityRecord,
    DiscoveryScope,
    DistrictRecord,
    FanoutSettings,
    GridSettings,
    KeywordRecord,
    PageRequest,
    PlannedQuery,
    advance_cursor,
    expand_queries,
    grid_tiles_for_city,
    next_page_request,
    start_cursor,
)


def _query(
    *,
    query_key: str = "query-1",
    page_size: int = 2,
    max_results: int = 5,
) -> PlannedQuery:
    return PlannedQuery(
        query_key=query_key,
        text_query="clinic in Dubai",
        country="AE",
        niche="CLINICS",
        language="en",
        city="Dubai",
        city_geoname_id=292223,
        page_size=page_size,
        max_results=max_results,
    )


def test_expands_english_and_arabic_keywords() -> None:
    scope = DiscoveryScope("ae", "real_estate")
    keywords = [
        KeywordRecord("REAL_ESTATE", "en", "real estate agency"),
        KeywordRecord("REAL_ESTATE", "ar", "عقارات", ("AE", "SA")),
    ]
    cities = [CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403)]

    queries = expand_queries(scope, keywords, cities)

    assert [query.language for query in queries] == ["en", "ar"]
    assert queries[0].text_query == "real estate agency in Dubai"
    assert queries[1].text_query == "عقارات في Dubai"
    assert all(query.country == "AE" for query in queries)
    assert all(query.niche == "REAL_ESTATE" for query in queries)


def test_missing_keyword_language_does_not_generate_queries() -> None:
    scope = DiscoveryScope("GB", "SAAS")
    cities = [CityRecord(2643743, "GB", "London", 51.5072, -0.1276)]

    english_only = expand_queries(
        scope,
        [KeywordRecord("SAAS", "en", "SaaS")],
        cities,
    )
    assert [query.language for query in english_only] == ["en"]

    arabic_only = expand_queries(
        scope,
        [KeywordRecord("SAAS", "ar", "برمجيات")],
        cities,
    )
    assert [query.language for query in arabic_only] == ["ar"]


def test_filters_disabled_wrong_niche_and_out_of_country_keywords() -> None:
    scope = DiscoveryScope("AE", "CLINICS")
    cities = [CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403)]

    queries = expand_queries(
        scope,
        [
            KeywordRecord("CLINICS", "en", "clinic", enabled=False),
            KeywordRecord("REAL_ESTATE", "en", "real estate agency"),
            KeywordRecord("CLINICS", "ar", "عيادة", ("SA",)),
            KeywordRecord("CLINICS", "en", "dental clinic"),
        ],
        cities,
    )

    assert len(queries) == 1
    assert queries[0].text_query == "dental clinic in Dubai"


def test_expands_districts_and_converts_radius_km_to_metres() -> None:
    scope = DiscoveryScope("AE", "REAL_ESTATE")
    city = CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403)
    districts = [
        DistrictRecord(292223, "Dubai Marina", 25.0805, 55.1403, 3.5, sort_order=2),
        DistrictRecord(292223, "JVC", 25.0600, 55.2000, 5.0, sort_order=1),
        DistrictRecord(292223, "Disabled", 25.0, 55.0, 3.0, enabled=False),
        DistrictRecord(999, "Other City", 24.0, 54.0, 3.0),
    ]

    queries = expand_queries(
        scope,
        [KeywordRecord("REAL_ESTATE", "en", "property broker")],
        [city],
        districts,
    )

    assert [query.district for query in queries] == ["JVC", "Dubai Marina"]
    assert [query.radius_m for query in queries] == [5000, 3500]
    assert queries[0].latitude == 25.0600
    assert queries[0].longitude == 55.2000
    assert all(query.city == "Dubai" for query in queries)
    assert all(query.city_geoname_id == 292223 for query in queries)


def test_city_level_expansion_when_no_enabled_districts() -> None:
    scope = DiscoveryScope("AE", "CLINICS")
    city = CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403)

    queries = expand_queries(
        scope,
        [KeywordRecord("CLINICS", "en", "clinic")],
        [city],
        [DistrictRecord(292223, "Disabled", 25.0, 55.0, 3.0, enabled=False)],
    )

    assert len(queries) == 1
    assert queries[0].district is None
    assert queries[0].radius_m is None
    assert queries[0].latitude == 25.0805
    assert queries[0].longitude == 55.1403


def test_district_without_coordinates_falls_back_to_city_centre() -> None:
    scope = DiscoveryScope("AE", "CLINICS")
    city = CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403)

    queries = expand_queries(
        scope,
        [KeywordRecord("CLINICS", "en", "clinic")],
        [city],
        [DistrictRecord(292223, "JVC", radius_km=4.25)],
    )

    assert len(queries) == 1
    assert queries[0].district == "JVC"
    assert queries[0].latitude == 25.0805
    assert queries[0].longitude == 55.1403
    assert queries[0].radius_m == 4250


def test_radius_conversion_and_validation() -> None:
    assert DistrictRecord(1, "JVC", radius_km=0.75).radius_m == 750
    assert DistrictRecord(1, "JVC", radius_km=3.5).radius_m == 3500

    with pytest.raises(ValueError):
        DistrictRecord(1, "JVC", radius_km=0)

    with pytest.raises(ValueError):
        DistrictRecord(1, "JVC", radius_km=50.01)


def test_pagination_planning_respects_page_and_result_limits() -> None:
    planned = _query(page_size=2, max_results=5)
    cursor = start_cursor(planned)

    request = next_page_request(planned, cursor)
    assert request == PageRequest(page_token=None, page_size=2)

    cursor = advance_cursor(
        planned,
        cursor,
        next_page_token="page-2",
        result_count=2,
    )
    assert cursor.pages_fetched == 1
    assert cursor.results_fetched == 2
    assert cursor.page_token == "page-2"
    assert cursor.exhausted is False

    request = next_page_request(planned, cursor)
    assert request == PageRequest(page_token="page-2", page_size=2)

    cursor = advance_cursor(
        planned,
        cursor,
        next_page_token="page-3",
        result_count=5,
    )
    assert cursor.results_fetched == 5
    assert cursor.exhausted is True
    assert cursor.page_token is None
    assert next_page_request(planned, cursor) is None


def test_pagination_uses_remaining_result_budget_as_page_size() -> None:
    planned = _query(page_size=2, max_results=3)
    cursor = start_cursor(planned)

    first = next_page_request(planned, cursor)
    assert first == PageRequest(page_token=None, page_size=2)

    cursor = advance_cursor(
        planned,
        cursor,
        next_page_token="page-2",
        result_count=2,
    )
    second = next_page_request(planned, cursor)
    assert second == PageRequest(page_token="page-2", page_size=1)


def test_pagination_exhausts_when_provider_has_no_next_page() -> None:
    planned = _query(page_size=2, max_results=5)
    cursor = start_cursor(planned)

    cursor = advance_cursor(
        planned,
        cursor,
        next_page_token=None,
        result_count=1,
    )

    assert cursor.results_fetched == 1
    assert cursor.exhausted is True
    assert cursor.page_token is None


def test_cursor_and_page_request_validation() -> None:
    planned = _query()
    cursor = start_cursor(planned)

    with pytest.raises(ValueError):
        next_page_request(_query(query_key="other"), cursor)

    with pytest.raises(ValueError):
        PageRequest(page_token=None, page_size=21)

    exhausted = advance_cursor(
        planned,
        cursor,
        next_page_token=None,
        result_count=0,
    )
    with pytest.raises(ValueError):
        advance_cursor(
            planned,
            exhausted,
            next_page_token=None,
            result_count=1,
        )


def test_settings_and_scope_validation() -> None:
    assert DiscoveryScope("ae", "real_estate").country == "AE"
    assert DiscoveryScope("ae", "real_estate").niche == "REAL_ESTATE"

    with pytest.raises(ValueError):
        DiscoveryScope("", "REAL_ESTATE")

    with pytest.raises(ValueError):
        DiscoveryScope("AE", "")

    with pytest.raises(ValueError):
        DiscoveryScope("A1", "REAL_ESTATE")

    with pytest.raises(ValueError):
        FanoutSettings(page_size=21)

    with pytest.raises(ValueError):
        FanoutSettings(max_results_per_query=61)

    with pytest.raises(ValueError):
        FanoutSettings(page_size=5, max_results_per_query=4)

    with pytest.raises(ValueError):
        FanoutSettings(max_queries=-1)

    with pytest.raises(ValueError):
        FanoutSettings(languages=("fr",))

    with pytest.raises(ValueError):
        FanoutSettings(languages=())


def test_max_queries_truncates_expansion() -> None:
    scope = DiscoveryScope("AE", "CLINICS")
    cities = [
        CityRecord(1, "AE", "Dubai", 25.0, 55.0),
        CityRecord(2, "AE", "Abu Dhabi", 24.4, 54.3),
    ]
    keywords = [
        KeywordRecord("CLINICS", "en", "clinic"),
        KeywordRecord("CLINICS", "en", "medical center"),
    ]

    queries = expand_queries(
        scope,
        keywords,
        cities,
        settings=FanoutSettings(max_queries=1),
    )

    assert len(queries) == 1
    assert queries[0].text_query == "clinic in Dubai"

    assert (
        expand_queries(
            scope,
            keywords,
            cities,
            settings=FanoutSettings(max_queries=0),
        )
        == ()
    )


def test_expansion_is_empty_without_matching_keywords_or_cities() -> None:
    scope = DiscoveryScope("AE", "CLINICS")
    cities = [CityRecord(1, "AE", "Dubai", 25.0, 55.0)]

    assert expand_queries(scope, [], cities) == ()
    assert (
        expand_queries(
            scope,
            [KeywordRecord("CLINICS", "en", "clinic")],
            [CityRecord(1, "SA", "Riyadh", 24.7, 46.7)],
        )
        == ()
    )

def test_grid_tiles_are_deterministic_and_cover_city_centre() -> None:
    city = CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403)
    settings = GridSettings(radius_km=5, tiles_per_axis=3)

    tiles = grid_tiles_for_city(city, settings)

    assert len(tiles) == 9
    assert [tile.key for tile in tiles[:3]] == [
        "grid:292223:0:0",
        "grid:292223:0:1",
        "grid:292223:0:2",
    ]
    centre = tiles[4]
    assert centre.row == 1 and centre.col == 1
    assert centre.lat == pytest.approx(city.lat)
    assert centre.lng == pytest.approx(city.lng)
    assert all(tile.radius_m == 5000 for tile in tiles)


def test_grid_fallback_is_used_only_when_districts_are_absent() -> None:
    scope = DiscoveryScope("AE", "CLINICS")
    city = CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403)
    keyword = KeywordRecord("CLINICS", "en", "clinic")

    tiled = expand_queries(
        scope,
        [keyword],
        [city],
        settings=FanoutSettings(max_queries=9),
        grid_settings=GridSettings(radius_km=4, tiles_per_axis=3),
    )
    assert len(tiled) == 9
    assert all(query.district is None for query in tiled)
    assert all(query.text_query == "clinic in Dubai" for query in tiled)
    assert all(query.radius_m == 4000 for query in tiled)

    district = DistrictRecord(292223, "JVC", 25.06, 55.2, 3.0)
    districted = expand_queries(
        scope,
        [keyword],
        [city],
        [district],
        grid_settings=GridSettings(radius_km=4, tiles_per_axis=3),
    )
    assert len(districted) == 1
    assert districted[0].district == "JVC"
    assert districted[0].text_query == "clinic in JVC"


def test_grid_falls_back_to_city_when_coordinates_are_missing() -> None:
    city = CityRecord(292223, "AE", "Dubai")
    assert grid_tiles_for_city(city, GridSettings()) == ()
