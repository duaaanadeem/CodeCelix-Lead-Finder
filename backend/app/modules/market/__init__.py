"""PUBLIC API for market and city management module. OWNER: Omaima Atif.

Other modules import ONLY from here (importlinter forbids reaching into router/repository/etc):

    from app.modules.market import validate_scope, expand_all_cities, get_cities, get_city_districts

    scope = await validate_scope(conn, country, niche, city_ids, all_cities)   # raises AppError(400)
    scope.city_ids                                                             # final list, already expanded
"""

from app.modules.market.router import router as market_router
from app.modules.market.admin_router import admin_router as market_admin_router
from app.modules.market.service import (
    ValidatedScope,
    validate_scope,
    expand_all_cities,
    get_cities,
    get_city_districts,
    list_markets,
    search_cities,
)

__all__ = [
    "market_router",
    "market_admin_router",
    "ValidatedScope",
    "validate_scope",
    "expand_all_cities",
    "get_cities",
    "get_city_districts",
    "list_markets",
    "search_cities",
]
