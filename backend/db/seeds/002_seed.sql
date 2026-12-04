-- CodeCelix Lead Finder : seed data (run after 001_init_schema.sql)
-- Cities come from the GeoNames loader (cities15000 + admin1CodesASCII), not from here.
-- First admin: create via app/CLI (needs a password hash), then: update users set role='admin' where email='...';
begin;

insert into countries (code, name, calling_code, sort_order) values
  ('AE','United Arab Emirates','+971',1),
  ('SA','Saudi Arabia','+966',2),
  ('QA','Qatar','+974',3),
  ('KW','Kuwait','+965',4),
  ('BH','Bahrain','+973',5),
  ('GB','United Kingdom','+44',6),
  ('US','United States','+1',7);

insert into niches (code, name) values
  ('REAL_ESTATE','Real Estate'),
  ('CLINICS','Clinics'),
  ('B2B_AGENCIES','B2B Agencies'),
  ('SAAS','SaaS');

-- matrix from spec section 1 (17 valid combos)
insert into country_niches (country, niche)
select g.c, k.n
from (values ('AE'),('SA'),('QA'),('KW'),('BH')) g(c),
     (values ('REAL_ESTATE'),('CLINICS')) k(n)
union all
select 'GB', k.n from (values ('CLINICS'),('B2B_AGENCIES'),('SAAS')) k(n)
union all
select 'US', k.n from (values ('REAL_ESTATE'),('CLINICS'),('B2B_AGENCIES'),('SAAS')) k(n);

-- keyword packs (spec section 6)
insert into niche_keywords (niche, language, keyword, applies_to_countries) values
  ('REAL_ESTATE','en','real estate agency',null),
  ('REAL_ESTATE','en','property broker',null),
  ('REAL_ESTATE','en','estate agent',null),
  ('REAL_ESTATE','en','property management',null),
  ('CLINICS','en','clinic',null),
  ('CLINICS','en','dental clinic',null),
  ('CLINICS','en','medical center',null),
  ('CLINICS','en','dermatology clinic',null),
  ('CLINICS','en','polyclinic',null),
  ('B2B_AGENCIES','en','digital marketing agency',null),
  ('B2B_AGENCIES','en','web development agency',null),
  ('B2B_AGENCIES','en','branding agency',null),
  ('B2B_AGENCIES','en','software consultancy',null),
  ('SAAS','en','SaaS',null),
  ('SAAS','en','B2B software company',null),
  ('SAAS','en','software platform',null);

insert into niche_keywords (niche, language, keyword, applies_to_countries) values
  ('REAL_ESTATE','ar','وكالة عقارية','{AE,SA,QA,KW,BH}'),
  ('REAL_ESTATE','ar','عقارات','{AE,SA,QA,KW,BH}'),
  ('REAL_ESTATE','ar','وسيط عقاري','{AE,SA,QA,KW,BH}'),
  ('CLINICS','ar','عيادة','{AE,SA,QA,KW,BH}'),
  ('CLINICS','ar','مركز طبي','{AE,SA,QA,KW,BH}'),
  ('CLINICS','ar','عيادة أسنان','{AE,SA,QA,KW,BH}');

-- limits (values from spec; max_cost_usd_per_job is a placeholder, tune it)
insert into app_limits (key, value, description) values
  ('max_leads_per_job',          '200',  'FR-03 upper bound (DB check also enforces 200)'),
  ('min_leads_per_job',          '1',    'FR-03 lower bound (UI may show 10)'),
  ('default_lead_count',         '50',   'Search form default'),
  ('daily_lead_cap_per_user',    '50',   'Per-user daily cap; users.daily_lead_cap overrides'),
  ('candidate_multiplier',       '15',   'max_candidates = multiplier x requested leads'),
  ('oversampling_factor',        '3',    'Keep inspection queue at ~3x remaining need'),
  ('max_cost_usd_per_job',       '20',   'PLACEHOLDER - tune after pilot'),
  ('inspection_timeout_seconds', '45',   'Hard timeout per site'),
  ('inspection_max_retries',     '2',    'Then UNKNOWN'),
  ('max_pages_per_site',         '5',    'homepage, /contact, /about, footer...'),
  ('per_domain_request_interval_seconds', '2', 'Rate limit per domain'),
  ('per_domain_max_concurrent',  '2',    'Per domain'),
  ('inspector_pool_min',         '5',    'Worker pool'),
  ('inspector_pool_max',         '20',   'Worker pool'),
  ('inspection_cache_days',      '30',   'FR-14'),
  ('lead_retention_months',      '12',   'Compliance'),
  ('many_cities_warning_threshold','100','UI warning for long/expensive jobs'),
  ('places_max_results_per_query','60',  'Google Text Search ceiling');

-- starting yield / ETA (spec section 5: Gulf RE+clinics ~40-60%, others ~5-25%). Replaced by v_niche_yield once history exists.
insert into yield_priors (country, niche, yield_ratio, minutes_p50, minutes_p90)
select country, niche,
       case when country in ('AE','SA','QA','KW','BH') then 0.50 else 0.15 end,
       case when country in ('AE','SA','QA','KW','BH') then 10   else 25   end,
       case when country in ('AE','SA','QA','KW','BH') then 18   else 45   end
from country_niches;

-- vendors (names from spec Rule 3 and Rule 4)
insert into chatbot_vendors (name, is_website_chatbot, is_whatsapp_automation, default_kind) values
  ('Intercom',true,false,'LIVE_CHAT'),
  ('Drift',true,false,'LIVE_CHAT'),
  ('Crisp',true,false,'LIVE_CHAT'),
  ('Tawk.to',true,false,'LIVE_CHAT'),
  ('Tidio',true,false,'LIVE_CHAT'),
  ('LiveChat',true,false,'LIVE_CHAT'),
  ('Zendesk',true,false,'LIVE_CHAT'),
  ('Freshchat',true,false,'LIVE_CHAT'),
  ('HubSpot Conversations',true,false,'LIVE_CHAT'),
  ('Olark',true,false,'LIVE_CHAT'),
  ('Zoho SalesIQ',true,false,'LIVE_CHAT'),
  ('JivoChat',true,false,'LIVE_CHAT'),
  ('Smartsupp',true,false,'LIVE_CHAT'),
  ('Userlike',true,false,'LIVE_CHAT'),
  ('LiveAgent',true,false,'LIVE_CHAT'),
  ('Podium',true,false,'LIVE_CHAT'),
  ('Chatbase',true,false,'AI_BOT'),
  ('Voiceflow',true,false,'AI_BOT'),
  ('Dialogflow Messenger',true,false,'AI_BOT'),
  ('Ada',true,false,'AI_BOT'),
  ('Botpress',true,true,'AI_BOT'),
  ('Landbot',true,true,'AI_BOT'),
  ('Kommunicate',true,true,'AI_BOT'),
  ('WATI',false,true,null),
  ('Respond.io',false,true,null),
  ('Interakt',false,true,null),
  ('AiSensy',false,true,null),
  ('Gupshup',false,true,null),
  ('Twilio',false,true,null),
  ('360dialog',false,true,null),
  ('ManyChat',false,true,null),
  ('Chatfuel',false,true,null),
  ('SleekFlow',false,true,null),
  ('Zoko',false,true,null),
  ('Trengo',false,true,null);

-- starter script-source signatures (Hammad extends/verifies these against the 40-page test lab)
insert into chatbot_signatures (vendor_id, match_type, pattern)
select v.id, 'SCRIPT_SRC', s.pattern
from (values
  ('Intercom','widget.intercom.io'),
  ('Drift','js.driftt.com'),
  ('Crisp','client.crisp.chat'),
  ('Tawk.to','embed.tawk.to'),
  ('Tidio','code.tidio.co'),
  ('LiveChat','cdn.livechatinc.com'),
  ('Zendesk','static.zdassets.com'),
  ('Freshchat','wchat.freshchat.com'),
  ('HubSpot Conversations','js.usemessages.com'),
  ('Olark','static.olark.com'),
  ('Zoho SalesIQ','salesiq.zoho.com'),
  ('JivoChat','code.jivosite.com'),
  ('Smartsupp','smartsuppchat.com'),
  ('Podium','connect.podium.com'),
  ('Botpress','cdn.botpress.cloud'),
  ('Landbot','cdn.landbot.io'),
  ('Voiceflow','cdn.voiceflow.com'),
  ('Kommunicate','widget.kommunicate.io'),
  ('Ada','static.ada.support'),
  ('Dialogflow Messenger','gstatic.com/dialogflow-console/fast/messenger')
) s(vendor, pattern)
join chatbot_vendors v on v.name = s.vendor;

commit;