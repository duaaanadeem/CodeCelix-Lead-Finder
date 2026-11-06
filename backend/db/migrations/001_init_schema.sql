-- =====================================================================
-- CodeCelix Lead Finder : schema v1   (PostgreSQL 16)
-- Owner: Muhammad Ali (Database & Auth)
-- Run order: 001_init_schema.sql  ->  002_seed.sql  ->  cities loader (GeoNames)
-- =====================================================================
begin;

create extension if not exists citext;
create extension if not exists pg_trgm;

-- ---------- shared helpers ------------------------------------------
create or replace function set_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

-- =====================================================================
-- 1. IDENTITY & ACCESS  (FR-12)   JWT access + refresh (lifetimes in env)
-- =====================================================================
create table users (
  id                 uuid primary key default gen_random_uuid(),
  email              citext not null unique,
  password_hash      text,                         -- null for Google-only users
  full_name          text,
  role               text not null default 'user' check (role in ('admin','user')),
  is_active          boolean not null default true,
  email_verified_at  timestamptz,
  token_version      int not null default 0,       -- bump => every access token for this user becomes invalid
  daily_lead_cap     int check (daily_lead_cap is null or daily_lead_cap >= 0),  -- null = use app_limits default
  failed_login_count int not null default 0,
  locked_until       timestamptz,
  last_login_at      timestamptz,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now()
);
create trigger trg_users_updated before update on users
  for each row execute function set_updated_at();

create table auth_identities (                     -- Google (or other OAuth) login
  id               uuid primary key default gen_random_uuid(),
  user_id          uuid not null references users(id) on delete cascade,
  provider         text not null check (provider in ('google')),
  provider_user_id text not null,
  created_at       timestamptz not null default now(),
  unique (provider, provider_user_id),
  unique (user_id, provider)
);

-- Store only the SHA-256 hex of the refresh token, never the token itself.
-- Rotation: every refresh revokes the old row (ROTATED) and inserts a new row in the same family_id.
-- If a revoked token is presented again => revoke the whole family (REUSE_DETECTED).
create table refresh_tokens (
  id             uuid primary key default gen_random_uuid(),   -- = jti
  user_id        uuid not null references users(id) on delete cascade,
  family_id      uuid not null,
  token_hash     char(64) not null unique,
  issued_at      timestamptz not null default now(),
  expires_at     timestamptz not null,
  last_used_at   timestamptz,
  revoked_at     timestamptz,
  revoked_reason text check (revoked_reason in
                   ('ROTATED','LOGOUT','LOGOUT_ALL','REUSE_DETECTED','PASSWORD_CHANGED','ADMIN')),
  replaced_by    uuid references refresh_tokens(id) on delete set null,
  user_agent     text,
  ip             inet,
  check (expires_at > issued_at),
  check ((revoked_at is null) = (revoked_reason is null))
);
create index refresh_tokens_user_active_idx on refresh_tokens (user_id) where revoked_at is null;
create index refresh_tokens_family_idx      on refresh_tokens (family_id);
create index refresh_tokens_expires_idx     on refresh_tokens (expires_at);   -- cleanup job

create table user_action_tokens (                  -- password reset / email verify
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null references users(id) on delete cascade,
  purpose    text not null check (purpose in ('PASSWORD_RESET','EMAIL_VERIFY')),
  token_hash char(64) not null unique,
  expires_at timestamptz not null,
  used_at    timestamptz,
  created_at timestamptz not null default now()
);
create index user_action_tokens_user_idx on user_action_tokens (user_id, purpose);

-- =====================================================================
-- 2. MARKET CATALOG  (FR-01, FR-02, FR-13, FR-15)  -- all config, no hard-coding
-- =====================================================================
create table countries (
  code         char(2) primary key check (code = upper(code)),   -- ISO-2: AE SA QA KW BH GB US
  name         text not null unique,
  calling_code text,
  enabled      boolean not null default true,   -- rollout gate: enable per country after golden-set check
  sort_order   int not null default 0
);

create table niches (
  code    text primary key check (code ~ '^[A-Z][A-Z0-9_]*$'),   -- REAL_ESTATE CLINICS B2B_AGENCIES SAAS
  name    text not null,
  enabled boolean not null default true
);

create table country_niches (                      -- the matrix
  country char(2) not null references countries(code) on delete cascade,
  niche   text    not null references niches(code)    on delete cascade,
  enabled boolean not null default true,
  primary key (country, niche)
);

create table cities (                              -- GeoNames cities15000 (CC-BY 4.0, attribution required)
  geoname_id  bigint primary key,
  country     char(2) not null references countries(code) on delete cascade,
  admin1_code text,
  admin1      text,                                -- emirate / state / region (grouping + USA state filter)
  name        text not null,
  ascii_name  text,
  lat         numeric(9,6),
  lng         numeric(9,6),
  population  int,
  timezone    text,
  unique (geoname_id, country)                     -- target for composite FKs
);
create index cities_country_admin1_idx on cities (country, admin1_code);
create index cities_country_pop_idx    on cities (country, population desc nulls last);
create index cities_country_name_pfx   on cities (country, lower(name) text_pattern_ops);   -- prefix autocomplete
create index cities_name_trgm_idx      on cities using gin (name gin_trgm_ops);             -- contains autocomplete

create table city_districts (                      -- curated sub-areas (Dubai: Marina, JVC, Business Bay...)
  id              bigint generated always as identity primary key,
  city_geoname_id bigint not null references cities(geoname_id) on delete cascade,
  name            text not null,
  lat             numeric(9,6),
  lng             numeric(9,6),
  radius_km       numeric(5,2),
  sort_order      int not null default 0,
  enabled         boolean not null default true,
  unique (city_geoname_id, name)
);

create table niche_keywords (                      -- discovery keyword packs (English + Arabic)
  id                   bigint generated always as identity primary key,
  niche                text not null references niches(code) on delete cascade,
  language             text not null check (language in ('en','ar')),
  keyword              text not null,
  applies_to_countries char(2)[],                  -- null = every country that has this niche
  enabled              boolean not null default true,
  unique (niche, language, keyword)
);
create index niche_keywords_niche_idx on niche_keywords (niche) where enabled;

create table chatbot_vendors (                     -- admin-editable signature list
  id                     int generated always as identity primary key,
  name                   text not null unique,
  is_website_chatbot     boolean not null default false,   -- Rule 4
  is_whatsapp_automation boolean not null default false,   -- Rule 3
  default_kind           text check (default_kind in ('AI_BOT','LIVE_CHAT','UNKNOWN_WIDGET')),
  enabled                boolean not null default true
);

create table chatbot_signatures (
  id         int generated always as identity primary key,
  vendor_id  int not null references chatbot_vendors(id) on delete cascade,
  match_type text not null check (match_type in
               ('SCRIPT_SRC','JS_GLOBAL','DOM_ID','DOM_CLASS','NETWORK_HOST','TEXT_PATTERN')),
  pattern    text not null,
  enabled    boolean not null default true,
  unique (vendor_id, match_type, pattern)
);

create table app_limits (                          -- every tunable number (FR-03, section 5 limits)
  key         text primary key,
  value       jsonb not null,
  description text,
  updated_by  uuid references users(id) on delete set null,
  updated_at  timestamptz not null default now()
);
create trigger trg_app_limits_updated before update on app_limits
  for each row execute function set_updated_at();

create table yield_priors (                        -- starting yield/ETA for the estimate card (replaced by real history)
  country     char(2) not null,
  niche       text not null,
  yield_ratio numeric(4,3) not null check (yield_ratio between 0 and 1),
  minutes_p50 int not null,
  minutes_p90 int not null,
  primary key (country, niche),
  foreign key (country, niche) references country_niches(country, niche) on delete cascade
);

-- =====================================================================
-- 3. BUSINESSES & INSPECTIONS
-- =====================================================================
create table businesses (
  id               uuid primary key default gen_random_uuid(),
  name             text not null,
  canonical_domain text,                           -- lowercase, no scheme / www / path
  website_url      text,
  place_id         text,                           -- Google Places id (store the id only, see Places terms)
  external_ref     text,                           -- id from other providers (Companies House no., CQC id, NPI...)
  source           text not null,                  -- google_places | yelp | companies_house | cqc | apollo | osm ...
  country          char(2) not null references countries(code),
  city             text,
  city_geoname_id  bigint references cities(geoname_id) on delete set null,
  niche            text not null references niches(code),
  phone_e164       text check (phone_e164 is null or phone_e164 ~ '^\+[1-9][0-9]{6,14}$'),
  address          text,
  lat              numeric(9,6),
  lng              numeric(9,6),
  maps_url         text,
  first_seen_at    timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (canonical_domain),
  unique (place_id),
  check (canonical_domain is null or canonical_domain = lower(canonical_domain)),
  check (canonical_domain is not null or place_id is not null
         or external_ref is not null or phone_e164 is not null)     -- must have at least one dedup key
);
create unique index businesses_source_ref_uq on businesses (source, external_ref) where external_ref is not null;
create index businesses_country_niche_idx on businesses (country, niche);
create index businesses_city_idx          on businesses (city_geoname_id);
create index businesses_phone_idx         on businesses (phone_e164) where phone_e164 is not null;
create trigger trg_businesses_updated before update on businesses
  for each row execute function set_updated_at();

-- Inspections are IMMUTABLE: new check = new row (trigger below blocks UPDATE).
create table inspections (
  id                 uuid primary key default gen_random_uuid(),
  business_id        uuid not null references businesses(id) on delete cascade,
  inspector_version  text not null,
  tier               smallint check (tier in (1,2)),                 -- 1 = HTTP fetch, 2 = Playwright
  status             text not null check (status in ('OK','BLOCKED','TIMEOUT','NO_WEBSITE','ERROR')),
  status_detail      text,                                           -- captcha / cloudflare / dns / parked ...
  has_website        boolean not null,
  final_url          text,
  http_status        int,
  pages_checked      smallint not null default 0 check (pages_checked between 0 and 5),
  -- WhatsApp (Rule 2 + 3)
  wa_number_e164     text check (wa_number_e164 is null or wa_number_e164 ~ '^\+[1-9][0-9]{6,14}$'),
  wa_status          text check (wa_status in ('CONFIRMED','PROBABLE')),
  wa_rule            smallint check (wa_rule between 1 and 4),       -- which Rule-2 step matched
  wa_type            text not null default 'UNKNOWN' check (wa_type in ('MANUAL','AUTOMATED','UNKNOWN')),
  wa_type_confidence numeric(3,2) check (wa_type_confidence between 0 and 1),
  wa_source_url      text,
  wa_automation_vendor text,
  -- Website chatbot (Rule 4)
  chatbot_value      text not null default 'UNKNOWN' check (chatbot_value in ('YES','NO','UNKNOWN')),
  chatbot_vendor     text,
  chatbot_kind       text check (chatbot_kind in ('AI_BOT','LIVE_CHAT','UNKNOWN_WIDGET')),
  -- extras
  phone_public       text,
  email_public       text,
  confidence         numeric(3,2) check (confidence between 0 and 1),
  signals            jsonb not null default '{}'::jsonb,
  evidence_uri       text,                                           -- screenshot (S3)
  html_snapshot_uri  text,
  duration_ms        int,
  checked_at         timestamptz not null default now(),
  -- tri-state integrity: "not found" and "could not check" must never be confused
  check ((wa_number_e164 is not null) = (wa_status is not null)),
  check (wa_number_e164 is not null or wa_type = 'UNKNOWN'),
  check (wa_status is distinct from 'PROBABLE' or wa_type = 'UNKNOWN'),
  check (wa_type <> 'MANUAL' or status = 'OK'),
  check (chatbot_value <> 'NO'  or status = 'OK'),
  check (chatbot_value <> 'YES' or chatbot_kind is not null),
  check (chatbot_value = 'YES' or (chatbot_vendor is null and chatbot_kind is null)),
  check ((status = 'NO_WEBSITE') = (not has_website)),
  check (status <> 'NO_WEBSITE' or chatbot_value = 'UNKNOWN')
);
create index inspections_business_checked_idx on inspections (business_id, checked_at desc);
create index inspections_ok_cache_idx         on inspections (business_id, checked_at desc) where status = 'OK';  -- 30-day cache
create index inspections_wa_number_idx        on inspections (wa_number_e164) where wa_number_e164 is not null;

create or replace function inspections_immutable() returns trigger
language plpgsql as $$
begin
  raise exception 'inspections are immutable: insert a new row instead';
end $$;
create trigger trg_inspections_immutable before update on inspections
  for each row execute function inspections_immutable();

-- =====================================================================
-- 4. SEARCH JOBS  (FR-03, FR-05, FR-08, FR-10)
-- =====================================================================
create table search_jobs (
  id                   uuid primary key default gen_random_uuid(),
  user_id              uuid not null references users(id) on delete restrict,
  country              char(2) not null,
  niche                text not null,
  lead_count           int not null check (lead_count between 1 and 200),
  all_cities           boolean not null default false,
  filters              jsonb not null default
    '{"whatsapp_confirmed_only":true,"no_chatbot_only":false,"manual_whatsapp_only":false,"website_required":false,"exclude_previously_exported":true}'::jsonb
    check (jsonb_typeof(filters) = 'object'),
  status               text not null default 'QUEUED'
                         check (status in ('QUEUED','RUNNING','COMPLETED','PARTIAL','FAILED','CANCELLED')),
  stop_reason          text check (stop_reason in
                         ('TARGET_REACHED','CANDIDATES_EXHAUSTED','CANDIDATE_CAP','COST_CAP','CANCELLED','ERROR')),
  accepted_count       int not null default 0 check (accepted_count >= 0),   -- maintained by trigger on leads
  candidates_seen      int not null default 0,                               -- maintained by trigger on job_candidates
  max_candidates       int not null check (max_candidates > 0),              -- default 15 x lead_count (trigger)
  cost_usd             numeric(10,4) not null default 0,                     -- maintained by trigger on provider_usage
  cost_cap_usd         numeric(10,4),
  shortfall            jsonb,                                                -- {"no_website":n,"no_whatsapp":n,...}
  shortfall_message    text,                                                 -- "31 of 50 mili: ..."
  discovery_state      jsonb not null default '{}'::jsonb,                   -- orchestrator cursor for resume
  cancel_requested     boolean not null default false,
  worker_heartbeat_at  timestamptz,                                          -- crashed-worker detection
  error_message        text,
  estimate_minutes_p50 int,
  estimate_minutes_p90 int,
  idempotency_key      text,
  rerun_of             uuid references search_jobs(id) on delete set null,   -- re-run button (FR-10)
  created_at           timestamptz not null default now(),
  started_at           timestamptz,
  finished_at          timestamptz,
  updated_at           timestamptz not null default now(),
  foreign key (country, niche) references country_niches(country, niche),    -- invalid combo impossible at DB level
  unique (id, country),                                                      -- target for search_job_cities FK
  check (accepted_count <= lead_count),                                      -- invariant
  check (status not in ('COMPLETED','PARTIAL','FAILED','CANCELLED') or finished_at is not null),
  check (status <> 'COMPLETED' or accepted_count = lead_count)
);
create unique index search_jobs_idem_uq   on search_jobs (user_id, idempotency_key) where idempotency_key is not null;
create index search_jobs_user_created_idx on search_jobs (user_id, created_at desc);
create index search_jobs_active_idx       on search_jobs (status, worker_heartbeat_at) where status in ('QUEUED','RUNNING');
create index search_jobs_yield_idx        on search_jobs (country, niche, status);
create trigger trg_search_jobs_updated before update on search_jobs
  for each row execute function set_updated_at();

create or replace function search_jobs_defaults() returns trigger
language plpgsql as $$
declare v_enabled boolean;
begin
  -- country / niche / pair must all be enabled (the FK only proves the pair exists)
  select (c.enabled and n.enabled and cn.enabled) into v_enabled
  from country_niches cn
  join countries c on c.code = cn.country
  join niches n    on n.code = cn.niche
  where cn.country = new.country and cn.niche = new.niche;
  if not coalesce(v_enabled, false) then
    raise exception 'NICHE_NOT_ALLOWED_FOR_COUNTRY' using errcode = 'check_violation';
  end if;

  if new.max_candidates is null then
    new.max_candidates := new.lead_count *
      coalesce((select (value #>> '{}')::int from app_limits where key = 'candidate_multiplier'), 15);
  end if;
  return new;
end $$;
create trigger trg_search_jobs_defaults before insert or update of country, niche on search_jobs
  for each row execute function search_jobs_defaults();

create table search_job_cities (                   -- replaces city_ids[] : real FKs, per-city progress
  job_id          uuid   not null,
  city_id         bigint not null,
  country         char(2) not null,
  sort_order      int not null default 0,
  candidates_seen int not null default 0,
  exhausted       boolean not null default false,
  cursor_state    jsonb not null default '{}'::jsonb,
  primary key (job_id, city_id),
  foreign key (job_id, country)  references search_jobs(id, country)   on delete cascade,
  foreign key (city_id, country) references cities(geoname_id, country)  -- city MUST belong to the job's country
);
create index search_job_cities_pending_idx on search_job_cities (job_id, sort_order) where not exhausted;

-- every discovered business of a job + its fate (dedup, retry, shortfall breakdown, progress)
create table job_candidates (
  id            uuid primary key default gen_random_uuid(),
  job_id        uuid not null references search_jobs(id) on delete cascade,
  business_id   uuid not null references businesses(id) on delete cascade,
  city_id       bigint references cities(geoname_id) on delete set null,
  status        text not null default 'DISCOVERED'
                  check (status in ('DISCOVERED','QUEUED','INSPECTING','INSPECTED','ACCEPTED','REJECTED','FAILED')),
  reject_reason text check (reject_reason in
                  ('NO_WEBSITE','NO_WHATSAPP','WHATSAPP_PROBABLE_ONLY','FILTER_CONFIRMED_ONLY','FILTER_HAS_CHATBOT',
                   'FILTER_NOT_MANUAL','FILTER_WEBSITE_REQUIRED','ALREADY_EXPORTED','SUPPRESSED',
                   'DUPLICATE_WHATSAPP','INSPECTION_FAILED','TARGET_ALREADY_REACHED')),
  inspection_id uuid references inspections(id) on delete set null,
  from_cache    boolean not null default false,
  attempts      smallint not null default 0,
  last_error    text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (job_id, business_id),                                              -- dedup inside a job
  check (status <> 'REJECTED' or reject_reason is not null),
  check (reject_reason is null or status in ('REJECTED','FAILED'))
);
create index job_candidates_job_status_idx on job_candidates (job_id, status);
create index job_candidates_business_idx   on job_candidates (business_id);
create trigger trg_job_candidates_updated before update on job_candidates
  for each row execute function set_updated_at();

create or replace function job_candidates_count() returns trigger
language plpgsql as $$
begin
  update search_jobs set candidates_seen = candidates_seen + 1 where id = new.job_id;
  return new;
end $$;
create trigger trg_job_candidates_count after insert on job_candidates
  for each row execute function job_candidates_count();

-- =====================================================================
-- 5. LEADS, FEEDBACK, EXPORT  (FR-04, FR-06, FR-07, FR-09, FR-11)
-- =====================================================================
create table leads (
  id                 uuid primary key default gen_random_uuid(),
  job_id             uuid not null references search_jobs(id) on delete cascade,
  business_id        uuid not null references businesses(id)  on delete cascade,
  inspection_id      uuid not null references inspections(id) on delete cascade,
  -- denormalised from the (immutable) inspection by trigger, so filtering/sorting needs no join
  wa_number_e164     text not null check (wa_number_e164 ~ '^\+[1-9][0-9]{6,14}$'),   -- FR-04: no number, no lead
  wa_status          text not null check (wa_status in ('CONFIRMED','PROBABLE')),
  wa_type            text not null check (wa_type in ('MANUAL','AUTOMATED','UNKNOWN')),
  chatbot_value      text not null check (chatbot_value in ('YES','NO','UNKNOWN')),
  has_website        boolean not null,
  confidence         numeric(3,2),
  hot_lead           boolean generated always as (wa_type = 'MANUAL' and chatbot_value = 'NO') stored,
  exported_at        timestamptz,
  created_at         timestamptz not null default now(),
  unique (job_id, business_id),                    -- one business once per job
  unique (job_id, wa_number_e164)                  -- ... and one WhatsApp number once per job
);
create index leads_job_created_idx    on leads (job_id, created_at);
create index leads_job_hot_idx        on leads (job_id) where hot_lead;
create index leads_job_chatbot_idx    on leads (job_id, chatbot_value);
create index leads_job_watype_idx     on leads (job_id, wa_type);
create index leads_job_conf_idx       on leads (job_id, confidence desc nulls last);
create index leads_business_idx       on leads (business_id);
create index leads_created_idx        on leads (created_at);          -- 12-month retention sweep

create or replace function leads_before_insert() returns trigger
language plpgsql as $$
declare i inspections%rowtype;
begin
  select * into i from inspections where id = new.inspection_id;
  if not found then
    raise exception 'LEAD_INSPECTION_NOT_FOUND';
  end if;
  if i.business_id <> new.business_id then
    raise exception 'LEAD_INSPECTION_BUSINESS_MISMATCH';
  end if;
  if i.wa_number_e164 is null then
    raise exception 'LEAD_REQUIRES_WHATSAPP_NUMBER';
  end if;
  new.wa_number_e164 := i.wa_number_e164;
  new.wa_status      := i.wa_status;
  new.wa_type        := i.wa_type;
  new.chatbot_value  := i.chatbot_value;
  new.has_website    := i.has_website;
  new.confidence     := i.confidence;
  return new;
end $$;
create trigger trg_leads_before_insert before insert on leads
  for each row execute function leads_before_insert();

-- accepted_count is owned by the DB. If it would exceed lead_count the CHECK on search_jobs
-- rejects the insert, so parallel inspectors can never overshoot N.
create or replace function leads_after_insert() returns trigger
language plpgsql as $$
begin
  update search_jobs set accepted_count = accepted_count + 1 where id = new.job_id;
  return new;
end $$;
create trigger trg_leads_after_insert after insert on leads
  for each row execute function leads_after_insert();

create table lead_feedback (
  id         uuid primary key default gen_random_uuid(),
  lead_id    uuid not null references leads(id) on delete cascade,
  user_id    uuid not null references users(id) on delete cascade,
  type       text not null check (type in ('CORRECT','WRONG_WHATSAPP','WRONG_CHATBOT','NOT_RELEVANT')),
  note       text,
  created_at timestamptz not null default now(),
  unique (lead_id, user_id, type)
);
create index lead_feedback_lead_idx on lead_feedback (lead_id);
create index lead_feedback_type_idx on lead_feedback (type, created_at);

create table exports (
  id         uuid primary key default gen_random_uuid(),
  job_id     uuid not null references search_jobs(id) on delete cascade,
  user_id    uuid not null references users(id) on delete restrict,
  format     text not null check (format in ('csv','xlsx')),
  row_count  int not null check (row_count >= 0),
  filters    jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index exports_job_idx  on exports (job_id);
create index exports_user_idx on exports (user_id, created_at desc);

create table user_exported_businesses (            -- powers "Exclude leads I already exported"
  user_id           uuid not null references users(id) on delete cascade,
  business_id       uuid not null references businesses(id) on delete cascade,
  first_exported_at timestamptz not null default now(),
  primary key (user_id, business_id)
);

-- =====================================================================
-- 6. LIVE PROGRESS, COST, COMPLIANCE, AUDIT
-- =====================================================================
create table job_events (                          -- SSE replay (Last-Event-ID) + audit of the job run
  id         bigint generated always as identity primary key,
  job_id     uuid not null references search_jobs(id) on delete cascade,
  type       text not null,                        -- CandidatesDiscovered, BusinessInspected, LeadAccepted, ...
  payload    jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index job_events_job_idx     on job_events (job_id, id);
create index job_events_created_idx on job_events (created_at);          -- prune old events

create table provider_usage (                      -- admin cost dashboard (FR-13)
  id         bigint generated always as identity primary key,
  job_id     uuid references search_jobs(id) on delete set null,
  provider   text not null,                        -- google_places | yelp | companies_house | compute ...
  operation  text not null,                        -- text_search | place_details | inspection ...
  units      int not null default 1 check (units >= 0),
  cost_usd   numeric(10,4) not null default 0 check (cost_usd >= 0),
  created_at timestamptz not null default now()
);
create index provider_usage_job_idx      on provider_usage (job_id);
create index provider_usage_provider_idx on provider_usage (provider, created_at);

create or replace function provider_usage_cost() returns trigger
language plpgsql as $$
begin
  if new.job_id is not null and new.cost_usd > 0 then
    update search_jobs set cost_usd = cost_usd + new.cost_usd where id = new.job_id;
  end if;
  return new;
end $$;
create trigger trg_provider_usage_cost after insert on provider_usage
  for each row execute function provider_usage_cost();

create table suppression_list (                    -- "remove me" requests; store hashes only
  id         bigint generated always as identity primary key,
  kind       text not null check (kind in ('DOMAIN','PHONE','EMAIL','PLACE_ID')),
  value_hash char(64) not null,                    -- sha256 of the normalised value (app computes)
  reason     text,
  created_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now(),
  unique (kind, value_hash)
);

create table audit_log (
  id            bigint generated always as identity primary key,
  actor_user_id uuid references users(id) on delete set null,
  action        text not null,                     -- LOGIN, EXPORT, ADMIN_CONFIG_UPDATE, LEAD_DELETE ...
  entity_type   text,
  entity_id     text,
  metadata      jsonb not null default '{}'::jsonb,
  ip            inet,
  created_at    timestamptz not null default now()
);
create index audit_log_actor_idx  on audit_log (actor_user_id, created_at desc);
create index audit_log_entity_idx on audit_log (entity_type, entity_id);
create index audit_log_created_idx on audit_log (created_at);

-- =====================================================================
-- 7. VIEWS (read helpers for Mervat / Waqas / Fatima)
-- =====================================================================
create view v_job_progress as
select j.id as job_id, j.status, j.lead_count as target, j.accepted_count,
       count(c.id)                                              as candidates_found,
       count(c.id) filter (where c.inspection_id is not null)  as inspected,
       count(c.id) filter (where c.status = 'REJECTED')        as rejected,
       count(c.id) filter (where c.status = 'FAILED')          as failed
from search_jobs j
left join job_candidates c on c.job_id = j.id
group by j.id;

create view v_job_shortfall as                     -- feeds the PARTIAL explanation
select job_id, reject_reason, count(*) as n
from job_candidates
where reject_reason is not null
group by job_id, reject_reason;

create view v_niche_yield as                       -- real yield/ETA from history (estimate card)
select country, niche,
       count(*) as jobs,
       sum(accepted_count)::numeric / nullif(sum(candidates_seen), 0) as yield_ratio,
       -- minutes per accepted lead; estimate for a job = this x requested lead_count
       percentile_cont(0.5) within group (
         order by (extract(epoch from (finished_at - started_at)) / 60.0) / accepted_count) as minutes_per_lead_p50,
       percentile_cont(0.9) within group (
         order by (extract(epoch from (finished_at - started_at)) / 60.0) / accepted_count) as minutes_per_lead_p90
from search_jobs
where status in ('COMPLETED','PARTIAL')
  and started_at is not null and finished_at is not null and accepted_count > 0
group by country, niche;

create view v_user_daily_usage as                  -- quota: active jobs reserve lead_count, finished jobs count what was delivered
select user_id, (created_at at time zone 'UTC')::date as usage_date,
       count(*) as jobs,
       sum(case when status in ('QUEUED','RUNNING') then lead_count else accepted_count end) as leads_used
from search_jobs
where status <> 'FAILED'
group by user_id, (created_at at time zone 'UTC')::date;

commit;