from __future__ import annotations

import argparse
import gzip
import json
import math
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "backend" / "logistics" / "features" / "places" / "data"
HCMC_BBOX = (10.30, 11.55, 106.30, 107.60)
VN_BBOX = (8.0, 23.6, 102.0, 110.0)
ATTRIBUTION = ("© OpenStreetMap contributors (ODbL) | Admin 2025: thanglequoc (MIT), HuyChuong (CC BY 4.0) "
               "| Đóng gói: OpenGIS Việt Nam (maps.opengis.vn)")


def tiles_in_bbox(z, bbox):
    lat0, lat1, lon0, lon1 = bbox
    n = 2 ** z

    def xy(lat, lon):
        return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)

    x0, y1 = xy(lat0, lon0)
    x1, y0 = xy(lat1, lon1)
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def _polygons(geom):
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return list(geom["coordinates"])
    return []


def _lines(geom):
    if geom["type"] == "LineString":
        return [geom["coordinates"]]
    if geom["type"] == "MultiLineString":
        return list(geom["coordinates"])
    return []


def _ints(rings):
    return [[[int(round(x)), int(round(y))] for x, y in ring] for ring in rings]


def extract(mbtiles: Path, roads: bool):
    import mapbox_vector_tile as mvt

    con = sqlite3.connect(f"file:{mbtiles}?mode=ro", uri=True)

    def read(z, x, y):
        row = con.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                          (z, x, (2 ** z - 1) - y)).fetchone()
        if not row:
            return None
        data = row[0]
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        return mvt.decode(data, default_options={"y_coord_down": True})

    hcmc = {"zoom": 13, "attribution": ATTRIBUTION, "tiles": {}}
    road_out = {"zoom": 13, "attribution": ATTRIBUTION, "tiles": {}}
    for x, y in tiles_in_bbox(13, HCMC_BBOX):
        t = read(13, x, y)
        if not t:
            continue
        entry = {"extent": 4096, "water": [], "communes": []}
        for f in t.get("water", {}).get("features", []):
            entry["water"] += [_ints(p) for p in _polygons(f["geometry"])]
            entry["extent"] = t["water"].get("extent", 4096)
        for f in t.get("admin_commune", {}).get("features", []):
            props = f["properties"]
            for p in _polygons(f["geometry"]):
                entry["communes"].append({"name": props.get("full_name") or props.get("name"),
                                          "province": props.get("province_name"), "rings": _ints(p)})
        if entry["water"] or entry["communes"]:
            hcmc["tiles"][f"{x}/{y}"] = entry
        if roads:
            rl = []
            for f in t.get("transportation", {}).get("features", []):
                cls = f["properties"].get("class")
                for line in _lines(f["geometry"]):
                    rl.append({"class": cls, "line": _ints([line])[0]})
            if rl:
                road_out["tiles"][f"{x}/{y}"] = {"extent": 4096, "roads": rl}

    vn = {"zoom": 8, "attribution": ATTRIBUTION, "tiles": {}}
    for x, y in tiles_in_bbox(8, VN_BBOX):
        t = read(8, x, y)
        if not t or "admin_province" not in t:
            continue
        provs = []
        for f in t["admin_province"]["features"]:
            props = f["properties"]
            for p in _polygons(f["geometry"]):
                provs.append({"name": props.get("full_name") or props.get("name"), "rings": _ints(p)})
        vn["tiles"][f"{x}/{y}"] = {"extent": t["admin_province"].get("extent", 4096), "provinces": provs}
    return hcmc, vn, (road_out if roads else None)


def _write(obj, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    print(f"{path}: {len(obj['tiles'])} ô, {path.stat().st_size / 1e6:.2f} MB")


def _write_sqlite(layers, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    con.execute("CREATE TABLE tiles (zoom INTEGER NOT NULL, key TEXT NOT NULL, data BLOB NOT NULL, "
                "PRIMARY KEY (zoom, key))")
    con.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("attribution", ATTRIBUTION), ("source", "vietnam.mbtiles (OpenGIS Việt Nam, admin 2025)"),
        ("hcmc_bbox", json.dumps(HCMC_BBOX)), ("generator", "scripts/extract_map_layers.py")])
    n = 0
    for obj in layers:
        for key, entry in sorted(obj["tiles"].items()):
            raw = json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            con.execute("INSERT INTO tiles VALUES (?, ?, ?)", (obj["zoom"], key, gzip.compress(raw, 9, mtime=0)))
            n += 1
    con.commit()
    con.execute("VACUUM")
    con.close()
    print(f"{path}: {n} ô, {path.stat().st_size / 1e6:.2f} MB")


def main():
    ap = argparse.ArgumentParser(description="Trích các lớp bản đồ cần cho kiểm tra chất lượng toạ độ từ file vietnam.mbtiles (OpenGIS Việt Nam).")
    ap.add_argument("--mbtiles", required=True, type=Path)
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--roads", action="store_true", help="xuất thêm mạng đường (phân tích offline)")
    ap.add_argument("--roads-out", type=Path, help="nơi ghi mạng đường (mặc định cùng --out-dir)")
    args = ap.parse_args()
    hcmc, vn, roads = extract(args.mbtiles, args.roads)
    _write_sqlite([hcmc, vn], args.out_dir / "vn_geo_quality.sqlite")
    if roads:
        _write(roads, (args.roads_out or args.out_dir) / "roads_hcmc_z13.json.gz")


if __name__ == "__main__":
    main()
