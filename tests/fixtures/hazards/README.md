# Hazard fixtures (#96)

Real responses recorded on 2026-12-23 through the hardened client (`polite_fetch`, robots.txt checked):

| File | Source | Notes |
|---|---|---|
| `usgs_2.5_day.geojson` | `https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson` | whole response (30 quakes) |
| `gdacs_events4app.json` | `https://www.gdacs.org/gdacsapi/api/events/geteventlist/EVENTS4APP` | every non-wildfire event plus the first 20 wildfires of 100 |
| `eonet_open.json` | `https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=500` | every non-wildfire event plus the first 30 wildfires of 500; served as `application/rss+xml` although it is JSON |
| `firms_viirs_noaa20_south_asia_24h.csv` | `https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_South_Asia_24h.csv` | first 150 of 1,775 detections. The keyless regional file has the area API's VIIRS columns except `instrument` |
| `firms_modis_south_asia_24h.csv` | `https://firms.modaps.eosdis.nasa.gov/data/active_fire/modis-c6.1/csv/MODIS_C6_1_South_Asia_24h.csv` | whole response (121 detections); MODIS names its columns `brightness`/`bright_t31` and scores confidence 0-100 |

Trimmed files keep the provider's JSON structure; only list entries were dropped.
