# Integrating Orodruin into TRINETRA — issue redesign

- **Date:** 2026-12-17
- **Status:** Approved 2026-12-17. Raised as epic #93 with children #94–#103 (O1 = #94 … O10 = #103, in table order).
- **Upstream:** [Dev-next-gen/orodruin](https://github.com/Dev-next-gen/orodruin) at commit
  `a8ae00997c6b5ae762ac91f6f72eaee86880ba64`, AGPL-3.0, © Léo Camus (NextGen Labs).

## 1. Intent

TRINETRA reuses Orodruin's working code for live global sources, map layers, the actor graph and the tool-calling
analyst, instead of writing them from scratch. TRINETRA keeps its own login, authorization, safe fetching, evidence
store, provenance and tests. Every ported module is brought up to those standards before it merges.

## 2. Decisions (product owner, 2026-12-17)

- **Copy code, not just ideas.** TRINETRA adopts **AGPL-3.0**. Copied files keep Orodruin's copyright notice, and the
  repository gains a `NOTICE` / third-party section crediting Orodruin with the pinned commit.
- **Issue approach A:** one new epic with child issues, plus a short "Reuses Orodruin" section added to the existing
  issues it affects. Unrelated issues (desktop, OS, governance; about 50) are untouched. No issue is closed or
  recreated.

## 3. Out of scope (my call; product owner may add back)

Live public cameras (privacy), markets / crypto / prediction markets, live TV, Shodan, HIBP breaches, TomTom traffic,
weather, air quality, power plants, Google Photorealistic 3D tiles (client-exposed key), Orodruin's settings endpoint
that writes `.env` over HTTP (unsafe).

## 4. Rules every porting issue inherits

Each child issue repeats these as its execution rules:

1. Copy the Orodruin module with its AGPL header and a `Ported from orodruin@a8ae009:<path>` line, then adapt it.
2. **Outbound HTTP:** all through `backend/app/security/http_client.fetch`. No `requests` calls against
   configurable URLs.
3. **Access:** every endpoint is authenticated and role-checked. Orodruin's `allow_origins=["*"]` and open routes are
   not carried over.
4. **Storage:** collected data lands as raw evidence with provenance, then canonical records (#16, #45 model). Schema
   changes go through Alembic, not `create_all`.
5. **Tests:** written first. Parsers are tested against recorded real responses. Live checks go under
   `tests/integration/`, skipped offline.
6. **Keys** come from the environment only, are never returned by any API, and a missing key disables that source
   cleanly.
7. **Sources** respect robots.txt, rate limits, 429 / `Retry-After`, and each provider's terms. These are recorded in
   `config/source_registry.yaml`.

## 5. New issues

### E. EPIC: Integrate Orodruin live sources, map layers and analyst tools

Parent of O1–O10. Links #15, #17, #19, #20, #14. Upstream commit pinned above.

| # | Title | Ports from Orodruin | Feeds existing issue | Notes |
|---|---|---|---|---|
| O1 | Adopt AGPL-3.0 and credit Orodruin | `LICENSE`, `AUTHORS` | #9 | **Prerequisite for O2–O10.** Adds `LICENSE` (AGPL-3.0), `NOTICE`, README licence section, and CONTRIBUTING rule for ported-file headers. |
| O2 | Ingest GDELT 2.0 events with coordinates and actors | `ingest/gdelt.py`, `ingest/run.py`, `api/events.py`, `cameo.py` | #67, #68, #48, #53 | 15-min export files, no key. Each event already has a lat/lon (ActionGeo) → canonical event + location provenance `GDELT_ACTIONGEO`. Gives the live news map exact-ish incident points beside place-name matching. |
| O3 | Hazard layers: USGS earthquakes, GDACS, NASA EONET, NASA FIRMS fires | `api/quakes.py`, `ingest/gdacs.py`, `api/eonet.py`, `ingest/firms.py` | #68, #19, #53 | FIRMS needs a free `FIRMS_MAP_KEY`; others keyless. Overlaps the live news map's GDACS/USGS adapters: one implementation, shared. |
| O4 | Movement layers: AIS vessels, OpenSky aircraft, satellites | `ingest/aisstream.py`, `api/vessels.py`, `api/flights.py`, `api/satellites.py` | #19, #53 | AISStream and OpenSky need free accounts; satellites via SGP4 (adds `sgp4` dependency: justify in issue). Positions are time-stamped observations, not evidence documents: store latest position plus a bounded history. |
| O5 | Sanctions screening: OFAC and OpenSanctions | `ingest/ofac.py`, `ingest/opensanctions.py`, `api/sanctions.py` | #48, #49 | Bulk downloads (free). Screening results are leads for entity resolution (#49), never automatic matches. |
| O6 | Add Orodruin's news feeds to the source registry | `api/news.py` (`FEEDS`) | #67, #68 | ~35 feeds incl. French, Arabic and cyber. Each goes through `scripts/verify_feeds.py` before entering the registry. Counts toward the 50-source goal. |
| O7 | Actor co-occurrence graph | `api/graph.py`, `frontend/src/GraphView.jsx` | #50, #52 | Built from O2 events. Permission-filtered (#50). Port the React component into `frontend/components/graph/`. |
| O8 | Tool-calling analyst with cited, permission-aware answers | `api/chat.py`, `api/analysis.py`, `llm.py` | #54, #55, #20 | Keep the provider-neutral OpenAI-compatible client and tool loop. Every answer cites record ids; tools run as the signed-in user; UI-driving tools limited to `focus_map`, `toggle_layer`, `apply_filters`. Needs the AI design issue per CONTRIBUTING §1. |
| O9 | Hotspots and live alert feed in the command center | `api/hotspots.py`, `api/alerts.py`, `frontend/src/NewsTicker.jsx` | #44, #14 | Read models over O2/O3 data. |
| O10 | Evaluate 3D globe and basemaps | `frontend/src/MapView.jsx`, `GoogleGlobe.jsx`, `terminator.js` | #19, #53 | Orodruin uses MapLibre GL (+ Cesium); TRINETRA uses Leaflet. Deliverable: ADR choosing keep-Leaflet vs MapLibre, with a measured prototype. No Google 3D tiles. |

**Order:** O1 first. Then O2 and O6 (feed the live news map), O3, O9, O7, O5, O4, O8, O10.

## 6. Updates to existing issues

Each listed issue (16 in total) gets a "Reuses Orodruin" section naming the child issue(s) and files above:

#15, #67, #68 (O2, O3, O6) · #19, #53 (O2, O3, O4, O10) · #14, #44 (O9) · #17, #48 (O2, O5) · #49 (O5) · #50, #52 (O7) ·
#20, #54, #55 (O8) · #9 (O1).

## 7. Effect on the live news map plan

`docs/superpowers/plans/2026-12-17-live-news-map.md` (branch `docs/live-news-map-design`) stays as approved. O2 adds
GDELT event points as a further `FEED_COORDINATES` source, and O3 replaces that plan's own GDACS/USGS adapters (Tasks
6/6b), so they are written once. The plan gets a note pointing at O2/O3 when this design is approved.

## 8. Issue body template

Same structure as existing issues (#32): *Parent epic · Objective and scope · Ports from Orodruin (paths at the pinned
commit) · Required execution rules (§4) · Definition of done · Dependencies*. Label `enhancement`.
