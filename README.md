# Tees Valley Apprenticeships — a living dataset

The figures and boundaries behind RCVDA's Tees Valley apprenticeship dashboards: apprenticeship
starts, achievements and participation for the five Tees Valley local authorities (Darlington,
Hartlepool, Middlesbrough, Redcar & Cleveland, Stockton-on-Tees), with the Tees Valley total, the
North East region and England as benchmarks — broken down by apprenticeship level, age, sex,
ethnicity and sector subject area, with per-head rates and national/regional context (levy split,
provider type, achievement rate and vacancies).

This repo is the live source read over the jsDelivr CDN
(`cdn.jsdelivr.net/gh/rcvda/tees-valley-apprenticeships@main/data/apprenticeships-data.json`) by two
WordPress plugins, each a bundled-fallback consumer of this one dataset:

- **`rcvda-apprenticeships`** — the current-system dashboard (2020/21 onward) on Building our Futures.
- **`rcvda-apprenticeships-history`** — the long-view retrospective (2010/11 onward) on Community-Led Research.

## Files

- `data/apprenticeships-data.json` — the **year-aware** dashboard payload. `meta` carries the year
  arrays (`spine_years` 2010/11→latest for the long starts trend; `cuts_years` 2019/20→latest for the
  borough breakdowns; `ctx_years` for national/regional context; `snapshot_year` for ethnicity and
  sector subject area), the GSS codes, the source→URL registry, the learner-residence basis and the
  rounding note. Panels: `starts_trend`, `headline` (starts/achievements/participation), `by_level`,
  `by_age`, `by_sex`, `per_capita`, `ethnicity`, `ssa`, and `context` (levy, provider type,
  achievement rate, vacancies).
- `data/geo/tv-boroughs.geojson` — the five Local Authority District boundaries, keyed on the ONS GSS
  code (`LAD26CD`) so the choropleth joins by code, not by name.
- `data/vacancies-live.json` — weekly counts of live apprenticeship adverts for each borough, the Tees
  Valley, the North East and England, with a dated history row for each run. Counts only: no advert
  text, employer names or contact details. NHS Jobs and Civil Service Jobs adverts are held separately under
  `additional` and are not in the main counts.
- `fetch_vacancies.py` — writes `data/vacancies-live.json` from the DfE Display Advert API, placing each
  advert by workplace postcode through postcodes.io. Run weekly by `.github/workflows/weekly-vacancies.yml`,
  which reads the API key from the repository secret `DISPLAY_ADVERT_API_KEY`.
- `build.py` — the reproducible builder: reads the held DfE release from the canonical RCVDA Data
  store and writes `data/apprenticeships-data.json`. The raw DfE files (hundreds of MB) stay out of
  this repo.

## Provenance

Borough starts, achievements and participation by level, age and sex are from the DfE *Apprenticeships*
release, geography (local authority district) tables, which restate 2019/20 onward. Ethnicity and
sector subject area at borough level are a 2024/25 snapshot from the same release's detailed geography
table. The long starts trend 2010/11→2018/19 is from the DfE FE data library *apprenticeship starts
since May 2010 by local authority* series (learner-residence), spliced to the full-year release from
2019/20. Levy split, provider type, the achievement rate (national achievement rate tables) and
vacancies are published at England and North East level only. All DfE source data are Crown copyright,
available under the Open Government Licence v3.0. Boundaries are ONS Local Authority Districts (GSS-keyed), OGL v3.0.

## How it updates

The live advert counts refresh every Monday. Everything else comes from periodic official releases. On a new DfE *Apprenticeships* release, point
`build.py` at the newly held release in the Data store and re-run it, then commit the regenerated JSON.
jsDelivr caches `main` for up to ~12h, so the dashboards pick up a change within half a day of a push
(purge the file to force it sooner).

## Licensing

- **Data** (everything under `data/`): Creative Commons Attribution 4.0 International (CC BY 4.0) — see
  `data/LICENSE`. Underlying DfE source data are Crown copyright under the Open Government Licence v3.0.
- **Any code** (the builder): MIT — see `LICENSE`.

Please cite as in `CITATION.cff`.
