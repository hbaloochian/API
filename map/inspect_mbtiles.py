
import sqlite3
import json
import os

db_path = r"iran-shortbread.mbtiles"

con = sqlite3.connect(db_path)
cur = con.cursor()

print("========== MBTILES INFO ==========")

cur.execute("SELECT name, value FROM metadata")
metadata = dict(cur.fetchall())

for key, value in metadata.items():
    if key == "json":
        try:
            print("\nVECTOR LAYERS:")
            layers = json.loads(value).get("vector_layers", [])
            for layer in layers:
                print(json.dumps(layer, ensure_ascii=False, indent=2))
        except Exception:
            print(value)
    else:
        print(f"{key}: {value}")

print("\n========== ZOOM LEVELS ==========")

cur.execute("""
SELECT zoom_level, COUNT(*)
FROM tiles
GROUP BY zoom_level
ORDER BY zoom_level
""")

for row in cur.fetchall():
    print(f"Zoom {row[0]}: {row[1]} tiles")

print("\n========== DATABASE SIZE ==========")
print(round(os.path.getsize(db_path) / 1024 / 1024, 2), "MB")

con.close()
