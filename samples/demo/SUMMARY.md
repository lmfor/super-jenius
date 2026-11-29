12 leads.
qualified (every required criterion PASS): 0
disqualified (at least one FAIL): 2
needs_review (no FAIL, at least one UNKNOWN): 10

Field coverage. 'found' means we have a value with a source. Age found is still an estimate or a floor, not a birthday.
  owner name: 10/12
  owner email: 4/12
  phone: 8/12
  age estimate: 4/12
  employees: 1/12

Why rows stayed UNKNOWN (these were kept):
  5 to 100 employees: 11
  Owner, founder, or CEO is under 50: 11

Disqualified:
  Ten Point Financial Group: 5 to 100 employees
  Shield Your Mortgage: Owner, founder, or CEO is under 50

## Scoreboard

```
source  calls  hits  hit rate  fields  partials  errors  cost/found  note
website  12  10  83%  22  0  0  —  
texas_license  10  4  40%  5  0  0  —  2 skipped
duckduckgo  12  0  0%  0  0  12  —  DuckDuckGo asked for a human check (captcha). Add SERPER_API_KEY or BRAVE_API_KEY.
serper  0  0  —  0  0  0  —  no key. Add SERPER_API_KEY to .env
brave  0  0  —  0  0  0  —  no key. Add BRAVE_API_KEY to .env
serpapi  0  0  —  0  0  0  —  no key. Add SERPAPI_API_KEY to .env
google_cse  0  0  —  0  0  0  —  no key. Add GOOGLE_CSE_KEY and GOOGLE_CSE_CX to .env
email_patterns  8  0  0%  0  6  0  —  
hunter  0  0  —  0  0  0  —  no key. Add HUNTER_API_KEY to .env
enrichso  0  0  —  0  0  0  —  no key. Add ENRICHSO_API_KEY to .env
fullenrich  0  0  —  0  0  0  —  no key. Add FULLENRICH_API_KEY to .env
apollo  0  0  —  0  0  0  —  no key. Add APOLLO_API_KEY to .env
pdl  0  0  —  0  0  0  —  no key. Add PDL_API_KEY to .env
google_places  0  0  —  0  0  0  —  no key. Add GOOGLE_PLACES_API_KEY to .env
opencorporates  0  0  —  0  0  0  —  no key. Add OPENCORPORATES_API_TOKEN to .env
millionverifier  0  0  —  0  0  0  —  no key. Add MILLIONVERIFIER_API_KEY to .env
zerobounce  0  0  —  0  0  0  —  no key. Add ZEROBOUNCE_API_KEY to .env
neverbounce  0  0  —  0  0  0  —  no key. Add NEVERBOUNCE_API_KEY to .env
reoon  0  0  —  0  0  0  —  no key. Add REOON_API_KEY to .env
naic_sbs  0  0  —  0  0  0  —  manual only. NAIC terms forbid automating the download.
nipr  0  0  —  0  0  0  —  no public API. NIPR sells subscriber access.
```
