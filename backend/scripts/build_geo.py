"""Builds the map data for the map scene from Natural Earth (public domain, naturalearthdata.com).

Boundaries use Natural Earth's India point-of-view file (ne_10m_admin_0_countries_ind), so Jammu and Kashmir,
Ladakh and Arunachal Pradesh are drawn as India's official maps show them. Never swap in a default
world file: the default draws disputed lines, which is not acceptable for an Indian product.

Usage (files from github.com/nvkelso/natural-earth-vector/tree/master/geojson):
  python scripts/build_geo.py <dir with ne_10m_admin_0_countries_ind.geojson,
                               ne_10m_admin_1_states_provinces.geojson, ne_10m_populated_places_simple.geojson>
Writes frontend/src/features/video-templates/geo/{india,world}.json and backend/app/assets/gazetteer.json.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDIA_BOX = (60.0, 4.0, 100.0, 39.0)  # neighbours drawn faintly around India


def _dp(points, tol):
    """Douglas-Peucker line simplification."""
    if len(points) < 3:
        return points
    (x1, y1), (x2, y2) = points[0], points[-1]
    dx, dy = x2 - x1, y2 - y1
    norm = (dx * dx + dy * dy) ** 0.5 or 1e-12
    far, index = 0.0, 0
    for i in range(1, len(points) - 1):
        x, y = points[i]
        d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / norm
        if d > far:
            far, index = d, i
    if far <= tol:
        return [points[0], points[-1]]
    return _dp(points[: index + 1], tol)[:-1] + _dp(points[index:], tol)


def _shape(geometry, tol, digits, box=None):
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    out = []
    for poly in polys:
        rings = []
        for ring in poly:
            if box and not any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in ring):
                break
            mid = len(ring) // 2  # a closed ring starts and ends on one point: simplify its halves
            small = [[round(x, digits), round(y, digits)] for x, y in _dp(ring[: mid + 1], tol)[:-1] + _dp(ring[mid:], tol)]
            if len(small) >= 4:
                rings.append(small)
        if rings:
            out.append(rings)
    return {"type": "MultiPolygon", "coordinates": out} if out else None


def countries(src: Path, tol, digits, box=None):
    features = []
    for f in json.loads(src.read_text(encoding="utf-8"))["features"]:
        geometry = _shape(f["geometry"], tol, digits, box)
        if geometry:
            features.append({"type": "Feature", "properties": {"iso": f["properties"]["ADM0_A3"]}, "geometry": geometry})
    return {"type": "FeatureCollection", "features": features}


def gazetteer(folder: Path) -> dict:
    places: dict[str, list[float]] = {}

    def add(name, lat, lon):
        if name:
            places.setdefault(name.strip().lower(), [round(lat, 3), round(lon, 3)])

    for f in json.loads((folder / "ne_10m_admin_0_countries_ind.geojson").read_text(encoding="utf-8"))["features"]:
        p = f["properties"]
        for key in ("NAME", "NAME_LONG", "ADMIN"):
            add(p.get(key), p["LABEL_Y"], p["LABEL_X"])
    for f in json.loads((folder / "ne_10m_admin_1_states_provinces.geojson").read_text(encoding="utf-8"))["features"]:
        p = f["properties"]
        if p.get("adm0_a3") == "IND":
            add(p.get("name"), p["latitude"], p["longitude"])
    for f in json.loads((folder / "ne_10m_populated_places_simple.geojson").read_text(encoding="utf-8"))["features"]:
        p = f["properties"]
        if p.get("adm0_a3") == "IND" or p.get("scalerank", 9) <= 4 or "capital" in (p.get("featurecla") or "").lower():
            for key in ("name", "nameascii"):
                add(p.get(key), p["latitude"], p["longitude"])
    for alias, name in {"delhi": "new delhi", "bombay": "mumbai", "calcutta": "kolkata", "madras": "chennai",
                        "bengaluru": "bangalore", "usa": "united states of america", "us": "united states of america",
                        "uk": "united kingdom", "england": "united kingdom"}.items():
        if name in places:
            places.setdefault(alias, places[name])
    return dict(sorted(places.items()))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    src = folder / "ne_10m_admin_0_countries_ind.geojson"
    geo = ROOT / "frontend" / "src" / "features" / "video-templates" / "geo"
    geo.mkdir(exist_ok=True)
    (geo / "india.json").write_text(json.dumps(countries(src, 0.03, 2, INDIA_BOX), separators=(",", ":")), encoding="utf-8")
    (geo / "world.json").write_text(json.dumps(countries(src, 0.35, 1), separators=(",", ":")), encoding="utf-8")
    out = ROOT / "backend" / "app" / "assets" / "gazetteer.json"
    out.write_text(json.dumps(gazetteer(folder), separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    for p in (geo / "india.json", geo / "world.json", out):
        print(p.name, p.stat().st_size)
