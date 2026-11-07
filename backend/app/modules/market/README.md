# Market module (Omaima's task) - how to add it

Unzip into the repo root so the paths below land inside `backend/`:

    app/modules/market/{__init__,schemas,repository,service,router,admin_router,geonames_loader}.py
    app/main.py                                  (2 imports/lines added: market_router, market_admin_router)
    tests/matrix/test_matrix.py
    tests/modules/market/test_market.py

## Run
    cd backend
    python db/migrate.py                         # tables + seed (7 countries, 17 combos)
    python -m app.modules.market.geonames_loader --download     # loads cities + curated Gulf districts
    uvicorn app.main:app --reload                # then open http://localhost:8000/docs
    pytest tests/matrix tests/modules/market

## Endpoints (login required, Bearer token or cookie)
    GET  /v1/markets                              [{country, country_name, calling_code, niches[]}]
    GET  /v1/markets/{cc}/cities?q=&admin1=&limit={cities[], total, attribution}
    GET  /v1/markets/{cc}/regions                 emirates/states with city counts
    admin only:
    GET/PUT /v1/admin/country-niches              the matrix
    PUT  /v1/admin/countries/{cc}                 {"enabled": bool} rollout gate
    GET/PUT /v1/admin/city-districts/{city_id}    curated districts

## For Mervat (search module)
    from app.modules.market import validate_scope, expand_all_cities, get_cities, get_city_districts
    scope = await validate_scope(conn, req.country, req.niche, req.city_ids, req.all_cities)
    # raises AppError 400: COUNTRY_NOT_SUPPORTED / NICHE_NOT_ALLOWED_FOR_COUNTRY /
    #                      CITY_NOT_IN_COUNTRY / NO_CITIES_SELECTED
    # scope.city_ids is the final list (already expanded when all_cities=true)

## For Huzaifa (discovery fan-out)
    cities    = await get_cities(conn, scope.city_ids)          # [{id, name, admin1, lat, lng, population, ...}]
    districts = await get_city_districts(conn, scope.city_ids)  # {city_id: [{name, lat, lng, radius_km}]}; absent = use grid tiles
