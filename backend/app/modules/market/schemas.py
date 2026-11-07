"""Pydantic schemas for markets, countries, niches, and cities. OWNER: Omaima.

Response shapes match what the frontend (frontend/lib/api/search.ts) already parses:
  - GET /v1/markets                -> list of {country, country_name, niches: [str]}
  - GET /v1/markets/{cc}/cities    -> {cities: [{id, name, admin1, ...}], total}
"""

from pydantic import BaseModel, Field, field_validator

GEONAMES_ATTRIBUTION = (
    "City data from GeoNames (https://www.geonames.org), licensed under CC BY 4.0."
)


class MarketOut(BaseModel):
    country: str                      # ISO-2: AE SA QA KW BH GB US
    country_name: str
    calling_code: str | None = None
    niches: list[str]                 # allowed niche codes for this country


class CityOut(BaseModel):
    id: int                           # GeoNames id (this is what city_ids in POST /search-jobs refers to)
    name: str
    admin1: str | None = None         # emirate / state / region (used for grouping + USA state filter)
    admin1_code: str | None = None
    country: str
    lat: float | None = None
    lng: float | None = None
    population: int | None = None


class CitiesResponse(BaseModel):
    cities: list[CityOut]
    total: int                        # total matches (before `limit`), for the "N selected / N total" counter
    attribution: str = GEONAMES_ATTRIBUTION


class RegionOut(BaseModel):
    code: str | None = None
    name: str
    city_count: int


class RegionsResponse(BaseModel):
    regions: list[RegionOut]


# ---------------------------------------------------------------- admin

class CountryNicheItem(BaseModel):
    country: str = Field(min_length=2, max_length=2)
    niche: str = Field(min_length=1)
    enabled: bool = True

    @field_validator("country", "niche")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()


class CountryNichesUpdateRequest(BaseModel):
    items: list[CountryNicheItem] = Field(min_length=1, max_length=200)


class CountryEnabledRequest(BaseModel):
    enabled: bool


class DistrictIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    radius_km: float | None = Field(default=None, gt=0, lt=1000)   # numeric(5,2) in DB
    sort_order: int = 0
    enabled: bool = True


class DistrictsReplaceRequest(BaseModel):
    districts: list[DistrictIn] = Field(max_length=100)


class DistrictOut(DistrictIn):
    id: int
    city_geoname_id: int
