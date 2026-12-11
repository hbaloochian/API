#!/usr/bin/env python3
"""Extract only Iran's country-border segments from the Shortbread MBTiles.

The Natural Earth country polygon is used only as a reference mask.
The output coordinates are taken from the user's own MBTiles, so the
result remains aligned with the offline basemap.

Run from the project root:
    pip install mapbox-vector-tile shapely
    python ./prepare_iran_boundary_from_mbtiles.py
"""
import gzip
import json
import math
import sqlite3
import urllib.request
from pathlib import Path

try:
    import mapbox_vector_tile
    from shapely.geometry import shape, LineString, Point, mapping, box
    from shapely.ops import unary_union, linemerge
except ImportError as exc:
    raise SystemExit(
        "Install dependencies first: pip install mapbox-vector-tile shapely"
    ) from exc

ROOT = Path(__file__).resolve().parent
MBTILES = ROOT / "map" / "iran-shortbread.mbtiles"
OUT = ROOT / "static" / "boundaries" / "iran-border.geojson"
MASK_URL = "https://raw.githubusercontent.com/datasets/geo-countries/master/data/countries.geojson"

ZOOM = 10
MIN_LON, MIN_LAT, MAX_LON, MAX_LAT = 43.0, 23.0, 64.5, 41.0

# A segment must stay near the reference border and follow its local direction.
# This rejects short cross-border "ticks" that merely cross the old wide buffer.
# Increased from 0.10 degrees after visual validation showed missing border stretches.
MAX_DISTANCE_DEGREES = 0.24
MIN_DIRECTION_DOT = 0.48  # allow generalized tile edges to differ by up to ~61 degrees
TANGENT_SAMPLE_DEGREES = 0.025

if not MBTILES.exists():
    raise SystemExit(f"MBTiles not found: {MBTILES}")

print("Downloading country mask (used only to identify Iran's boundary)...")
request = urllib.request.Request(
    MASK_URL, headers={"User-Agent": "IranBoundaryExtractor/2.0"}
)
with urllib.request.urlopen(request, timeout=60) as response:
    countries = json.loads(response.read().decode("utf-8"))

iran = None
for feature in countries.get("features", []):
    props = feature.get("properties", {})
    name = str(
        props.get("ADMIN") or props.get("name") or props.get("NAME") or ""
    ).strip().lower()
    if name in {"iran", "iran (islamic republic of)"}:
        iran = shape(feature["geometry"])
        break

if iran is None:
    raise SystemExit("Could not find Iran in the downloaded country mask.")

# Normalize the polygon boundary into individual LineStrings for local tangent tests.
def collect_lines(geometry):
    if geometry.is_empty:
        return []
    if geometry.geom_type == "LineString":
        return [geometry]
    if hasattr(geometry, "geoms"):
        result = []
        for part in geometry.geoms:
            result.extend(collect_lines(part))
        return result
    return []

reference_lines = collect_lines(iran.boundary)
if not reference_lines:
    raise SystemExit("The Iran reference polygon has no usable boundary lines.")

def nearest_reference_tangent(point):
    """Return (distance, tangent vector) for the closest reference-border segment."""
    best_distance = float("inf")
    best_tangent = None

    for reference_line in reference_lines:
        distance = reference_line.distance(point)
        if distance >= best_distance:
            continue

        position = reference_line.project(point)
        line_length = reference_line.length
        if line_length <= 0:
            continue

        delta = min(TANGENT_SAMPLE_DEGREES, max(line_length / 20.0, 1e-6))
        before = reference_line.interpolate(max(0.0, position - delta))
        after = reference_line.interpolate(min(line_length, position + delta))

        dx = after.x - before.x
        dy = after.y - before.y
        if abs(dx) + abs(dy) < 1e-12:
            continue

        # Correct longitude scale at the local latitude before comparing angles.
        cos_lat = max(0.15, math.cos(math.radians(point.y)))
        tangent = (dx * cos_lat, dy)
        norm = math.hypot(*tangent)
        if norm <= 0:
            continue

        best_distance = distance
        best_tangent = (tangent[0] / norm, tangent[1] / norm)

    return best_distance, best_tangent

def segment_matches_iran_border(a, b):
    midpoint = Point((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    distance, tangent = nearest_reference_tangent(midpoint)
    if tangent is None or distance > MAX_DISTANCE_DEGREES:
        return False

    cos_lat = max(0.15, math.cos(math.radians(midpoint.y)))
    vx = (b[0] - a[0]) * cos_lat
    vy = b[1] - a[1]
    length = math.hypot(vx, vy)
    if length <= 1e-12:
        return False

    direction = (vx / length, vy / length)
    alignment = abs(direction[0] * tangent[0] + direction[1] * tangent[1])
    return alignment >= MIN_DIRECTION_DOT

n = 2 ** ZOOM

def lonlat(tile_x, tile_y, px, py, extent):
    x = (tile_x + px / extent) / n
    y = (tile_y + py / extent) / n
    lon = x * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y))))
    return (lon, lat)

def tile_bounds(tile_x, tile_y):
    west = tile_x / n * 360 - 180
    east = (tile_x + 1) / n * 360 - 180
    north = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * tile_y / n))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (tile_y + 1) / n))))
    return box(west, south, east, north)

def tile_x(lon):
    return int((lon + 180.0) / 360.0 * n)

def tile_y(lat):
    lat = max(-85.05112878, min(85.05112878, lat))
    radians = math.radians(lat)
    return int((1 - math.asinh(math.tan(radians)) / math.pi) / 2 * n)

x0, x1 = tile_x(MIN_LON), tile_x(MAX_LON)
y0, y1 = tile_y(MAX_LAT), tile_y(MIN_LAT)
search_bounds = box(MIN_LON, MIN_LAT, MAX_LON, MAX_LAT)

connection = sqlite3.connect(str(MBTILES))
cursor = connection.cursor()
selected_segments = []
checked_tiles = 0
seen_features = 0
rejected_distance_or_direction = 0

try:
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            if not tile_bounds(tx, ty).intersects(search_bounds):
                continue

            # MBTiles stores TMS rows; vector tile coordinates use XYZ.
            tms_y = n - 1 - ty
            cursor.execute(
                "SELECT tile_data FROM tiles "
                "WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                (ZOOM, tx, tms_y),
            )
            row = cursor.fetchone()
            if not row:
                continue

            data = row[0]
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)

            decoded = mapbox_vector_tile.decode(data)
            boundary_layer = decoded.get("boundaries") or {}
            extent = boundary_layer.get("extent", 4096)

            for feature in boundary_layer.get("features", []):
                props = feature.get("properties", {})
                if str(props.get("admin_level")) not in {"2", "2.0"}:
                    continue

                geometry = feature.get("geometry") or {}
                geometry_type = geometry.get("type")
                coordinates = geometry.get("coordinates")
                if not coordinates:
                    continue

                if geometry_type == "LineString":
                    lines = [coordinates]
                elif geometry_type == "MultiLineString":
                    lines = coordinates
                else:
                    continue

                seen_features += 1
                for line in lines:
                    if not line or len(line) < 2:
                        continue

                    converted = [
                        lonlat(tx, ty, point[0], point[1], extent)
                        for point in line
                    ]

                    # Evaluate every original vector-tile edge separately.
                    # Keep accepted source edges intact; never append the whole
                    # feature just because it touched a broad buffer.
                    for index in range(len(converted) - 1):
                        a, b = converted[index], converted[index + 1]
                        if segment_matches_iran_border(a, b):
                            selected_segments.append(LineString([a, b]))
                        else:
                            rejected_distance_or_direction += 1

            checked_tiles += 1

        if (tx - x0 + 1) % 8 == 0:
            print(
                f"Processed {tx - x0 + 1}/{x1 - x0 + 1} tile columns; "
                f"selected edges: {len(selected_segments)}"
            )
finally:
    connection.close()

if not selected_segments:
    raise SystemExit(
        "No Iran border segments matched. Check the MBTiles and reference mask."
    )

merged = unary_union(selected_segments)
if merged.geom_type in {"MultiLineString", "GeometryCollection"}:
    merged = linemerge(merged)

if merged.is_empty:
    raise SystemExit("Boundary merge returned empty geometry.")

OUT.parent.mkdir(parents=True, exist_ok=True)
feature = {
    "type": "Feature",
    "properties": {
        "name": "Iran",
        "source": "Shortbread MBTiles; continuity-tuned distance and direction filter",
        "zoom": ZOOM,
        "reference_mask": "Natural Earth country polygon (selection only)",
    },
    "geometry": mapping(merged),
}
collection = {"type": "FeatureCollection", "features": [feature]}
OUT.write_text(
    json.dumps(collection, ensure_ascii=False),
    encoding="utf-8",
)

print(f"Done. Checked {checked_tiles} tiles.")
print(f"Admin-level-2 features inspected: {seen_features}")
print(f"Accepted source edges: {len(selected_segments)}")
print(f"Rejected source edges: {rejected_distance_or_direction}")
print(f"Output: {OUT}")
