"""Select a budgeted set of STAC acquisitions for site-by-month sampling."""

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
from math import isfinite
from pathlib import Path


def number(value, low, high, label):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} must be a number in [{low}, {high}]")
    return value


def point(pair):
    lon, lat = pair[:2]
    return number(lon, -180, 180, "longitude"), number(lat, -90, 90, "latitude")


def ring_location(site, ring):
    """Return 0 outside, 1 inside, or 2 on a ring boundary (planar lon/lat)."""
    x, y = site
    vertices = [point(vertex) for vertex in ring]
    if len(vertices) < 4 or vertices[0] != vertices[-1]:
        raise ValueError("expected a closed polygon ring with at least four positions")
    inside = False
    for (x1, y1), (x2, y2) in zip(vertices, vertices[1:]):
        if abs(x2 - x1) > 180:
            raise ValueError("split footprints at the antimeridian before planning")
        cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
        if abs(cross) < 1e-12 and min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2):
            return 2
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return int(inside)


def covers(site, polygons):
    for outer, *holes in polygons:
        if ring_location(site, outer) and all(ring_location(site, hole) != 1 for hole in holes):
            return True
    return False


@dataclass(frozen=True)
class Scene:
    id: str
    href: str
    size: int
    clear: Fraction
    slots: tuple


def candidates(catalog, request):
    sites = {name: point(coords) for name, coords in request["sites"].items()}
    months = set(request["months"])
    if not sites or not months or any(datetime.strptime(m, "%Y-%m").strftime("%Y-%m") != m for m in months):
        raise ValueError("provide named sites and UTC months formatted YYYY-MM")
    slots = sorted((site, month) for site in sites for month in months)
    max_cloud = number(request["max_cloud_percent"], 0, 100, "cloud threshold")
    if catalog["type"] != "FeatureCollection":
        raise ValueError("expected a STAC ItemCollection with type FeatureCollection")
    seen, scenes, excluded = set(), [], {}
    for item in catalog["features"]:
        key = item["id"]
        if key in seen:
            raise ValueError(f"duplicate scene id {key}")
        seen.add(key)
        props = item["properties"]
        when = datetime.fromisoformat(props["datetime"].replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError(f"{key}: timestamp needs an offset")
        month = when.astimezone(timezone.utc).strftime("%Y-%m")
        if month not in months:
            excluded[key] = "outside requested months"
            continue
        cloud = props.get("eo:cloud_cover")
        if cloud is None or number(cloud, 0, 100, "eo:cloud_cover") > max_cloud:
            excluded[key] = "cloud cover missing or above threshold"
            continue
        asset = item["assets"].get(request["asset_key"], {})
        size = asset.get("file:size")
        if type(size) is not int or size <= 0 or not asset.get("href"):
            excluded[key] = "requested asset, size or href missing"
            continue
        geom = item["geometry"]
        if geom["type"] not in ("Polygon", "MultiPolygon"):
            raise ValueError(f"{key}: expected a Polygon or MultiPolygon")
        polygons = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        hits = tuple((site, month) for site, coords in sites.items() if covers(coords, polygons))
        if hits:
            scenes.append(Scene(key, asset["href"], size, 1 - Fraction(str(cloud)) / 100, hits))
        else:
            excluded[key] = "footprint misses requested sites"
    return slots, scenes, excluded


def select(scenes, slots, budget, mode):
    scores = dict.fromkeys(slots, Fraction(0))
    remaining = list(scenes)
    picks = []
    covered = set()
    left = budget
    while remaining:
        options = []
        for scene in remaining:
            if scene.size > left:
                continue
            gain = sum(max(0, scene.clear - scores[slot]) for slot in scene.slots)
            if mode == "greedy" and gain == 0:
                continue
            priority = gain / scene.size if mode == "greedy" else scene.clear
            options.append((-priority, scene.size, scene.id, scene, gain))
        if not options:
            break
        _, _, _, scene, gain = min(options)
        left -= scene.size
        remaining.remove(scene)
        covered.update(scene.slots)
        for slot in scene.slots:
            scores[slot] = max(scores[slot], scene.clear)
        picks.append({"id": scene.id, "asset_href": scene.href, "bytes": scene.size,
                      "marginal_score": round(float(gain), 4)})
    return {"selected": picks, "bytes_used": budget - left, "slots_covered": len(covered),
            "slots_total": len(slots), "quality_score": round(float(sum(scores.values())), 4),
            "gaps": [{"site": site, "month": month} for site, month in slots if (site, month) not in covered]}


def plan(catalog, request):
    budget = request["budget_bytes"]
    if type(budget) is not int or budget < 0:
        raise ValueError("budget_bytes must be a nonnegative integer")
    slots, scenes, excluded = candidates(catalog, request)
    return {"budget_bytes": budget, "asset_key": request["asset_key"], "excluded": excluded,
            "plan": select(scenes, slots, budget, "greedy"),
            "clearest_first": select(scenes, slots, budget, "baseline")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("request", type=Path)
    args = parser.parse_args()
    try:
        result = plan(*(json.loads(path.read_text(encoding="utf-8")) for path in (args.catalog, args.request)))
    except (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
        parser.exit(2, f"Input error: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
