
import sqlite3
import gzip
import random
from collections import Counter
import mapbox_vector_tile

DB = r"iran-shortbread.mbtiles"

con = sqlite3.connect(DB)
cur = con.cursor()

print("========== BOUNDARY FEATURE ANALYSIS ==========")

levels = [4, 5, 6, 7, 8, 10, 12, 14]

for zoom in levels:
    cur.execute(
        "SELECT tile_data FROM tiles WHERE zoom_level=?",
        (zoom,)
    )

    tiles = cur.fetchall()

    # برای زوم‌های سنگین فقط ۱۵۰ کاشی بررسی می‌شوند
    if zoom >= 10 and len(tiles) > 150:
        tiles = random.sample(tiles, 150)

    counts = Counter()
    geometries = Counter()

    for (data,) in tiles:
        try:
            if data[:2] == b'\x1f\x8b':
                data = gzip.decompress(data)

            decoded = mapbox_vector_tile.decode(data)
            layer = decoded.get("boundaries", {})

            for feature in layer.get("features", []):
                props = feature.get("properties", {})
                level = props.get("admin_level")

                if level is not None:
                    counts[level] += 1
                    geometries[feature["geometry"]["type"]] += 1

        except Exception as e:
            print("Tile decode error:", str(e))

    print(f"\n========== ZOOM {zoom} ==========")
    print("Tiles checked:", len(tiles))
    print("Admin levels:", dict(counts))
    print("Geometry types:", dict(geometries))

con.close()

print("\n========== FINISHED ==========")
