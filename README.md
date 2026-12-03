# STAC Scene Planner

Which satellite images should you fetch when the clearest acquisitions keep revisiting the same site? This Python CLI turns a local SpatioTemporal Asset Catalog (STAC) search result into a download manifest for a multi-site time series. Give it a byte budget, sample locations and target months. It returns the selected asset URLs, the contribution of each scene, and every site-month still missing.

## Try the corridor study

Three synthetic monitoring sites need observations in June and July. The catalog contains narrow, low-cloud passes over the western site and wider passes spanning the corridor. The two selection methods share the same cloud filter and 4 MB budget.

| Selection method | Scenes | Bytes | Site-months covered | Quality score (max 6) |
| --- | ---: | ---: | ---: | ---: |
| Marginal quality gain per byte | 2 | 4,000,000 | 6 of 6 | 5.22 |
| Clearest scene first | 4 | 4,000,000 | 2 of 6 | 1.98 |

The clearest-first plan spends its entire budget on the western site. The planner accepts 10% cloud cover in June and 16% in July to reach all three sites. These numbers describe the included synthetic fixture. Its asset URLs are placeholders.

```sh
python planner.py scenes.json request.json
python -m unittest -v
```

Requires Python 3.10+ and uses the standard library. The example runs offline. To save a manifest, redirect the first command's output to a JSON file.

## How a scene earns its place

1. Build one slot per site and UTC month. Keep scenes within the requested months and cloud threshold that have a footprint over a site and a known byte size for the requested asset.
2. For each slot, keep the highest scene-level clarity seen so far, where clarity equals one minus the cloud fraction. Sum those values across slots. Repeated passes improve the score only when they offer a clearer observation.
3. Among acquisitions that fit the remaining budget, choose the largest score improvement per byte. Break ties by smaller asset size, then by scene ID. Stop when no affordable scene improves the score.

The baseline orders the same eligible acquisitions by cloud cover, using the same tie breakers. The JSON includes independent selections for both methods. A gap means no selected footprint contains that site's point during the month.

## Use your own catalog

Supply a local GeoJSON FeatureCollection of STAC Items. Each item needs a unique `id`, an offset-aware `properties.datetime`, a Polygon or MultiPolygon footprint, and `properties["eo:cloud_cover"]` on the 0–100 scale. The chosen asset needs an `href` and positive integer `file:size` in bytes. Use one common asset key across the collection. The bundled [request](request.json) specifies WGS84 coordinates as longitude then latitude. The output records items excluded by the date, quality, asset or footprint filters.

The method estimates quality from whole-scene metadata. Clouds can still obscure a particular site. Footprint membership uses planar longitude/latitude, includes polygon edges, and supports holes. Split geometries crossing the antimeridian before use. The greedy selection is a heuristic, and intentionally small in-memory catalogs suit this implementation. For model training, the downstream pipeline still needs to fetch imagery, align bands and resolution, apply pixel-level cloud masks and construct spatially independent splits.

## Where it fits

STAC gives Earth-observation catalogs a shared language for describing assets in space and time. Recent geospatial foundation-model workflows combine satellite data with other spatial signals. This project focuses on a reproducible step before model training or inference: deciding which acquisitions to retrieve and making sampling gaps visible. [OGC STAC standard](https://www.ogc.org/standards/stac/) · [Google Research on Earth AI](https://research.google/blog/google-earth-ai-unlocking-geospatial-insights-with-foundation-models-and-cross-modal-reasoning/)
