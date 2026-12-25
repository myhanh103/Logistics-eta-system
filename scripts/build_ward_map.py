import gzip
import json
import math
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

HCM = "thanhphohochiminh"
GEO = Path(__file__).resolve().parents[1] / "backend/logistics/features/places/data"
OUT = GEO / "hcm_wards_2025.json"


def key(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFD", s.lower().replace("đ", "d")).encode("ascii", "ignore").decode())


def centers(names):
    pieces = {}
    for tile_key, data in sqlite3.connect(GEO / "vn_geo_quality.sqlite").execute("SELECT key, data FROM tiles WHERE zoom = 13"):
        tx, ty = map(int, tile_key.split("/"))
        for c in json.loads(gzip.decompress(data))["communes"]:
            for x, y in ((x, y) for x in range(64, 4096, 128) for y in range(64, 4096, 128)):
                inside = False
                for ring in c["rings"]:
                    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
                        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                            inside = not inside
                if inside:
                    pieces.setdefault(key(c["name"]), set()).add((tx * 32 + x // 128, ty * 32 + y // 128))
    out = {}
    for name in names:
        cells = pieces.get(key(name))
        if not cells:
            continue
        core = cells
        while inner := {(x, y) for x, y in core if {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} <= core}:
            core = inner
        x, y = sorted(core)[len(core) // 2]
        n = 2 ** 13 * 32
        out[name] = [round(math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 0.5) / n)))), 5), round((x + 0.5) / n * 360 - 180, 5)]
    return out


def main(data_dir):
    conv = json.loads((Path(data_dir) / "converter_2025.json").read_text(encoding="utf-8"))
    db = sqlite3.connect(Path(data_dir) / "dataset.db")
    new_names = {k: w for w, k in db.execute("SELECT ward, wardKey FROM admin_units WHERE provinceKey = ?", (HCM,))}
    to_new = {}
    for new, olds in conv["DICT_PROVINCE_WARD_NO_DIVIDED"][HCM].items():
        for old in olds:
            to_new.setdefault(old, set()).add(new)
    for old, parts in conv["DICT_PROVINCE_WARD_DIVIDED"][HCM].items():
        to_new.setdefault(old, set()).update(p["newWardKey"] for p in parts)
    provinces = conv["DICT_PROVINCE"][HCM]
    districts = {}
    for p, d, w in db.execute("SELECT provinceKey, district, ward FROM admin_units_legacy WHERE provinceKey IN (%s) AND ward IS NOT NULL "
                              "ORDER BY districtCode, wardCode" % ",".join("?" * len(provinces)), provinces):
        news = sorted(new_names[n] for n in to_new.get(f"{p}_{key(d)}_{key(w)}", ()))
        if news:
            districts.setdefault(d, {})[w] = news
    out = {"source": "vietnamadminunits 1.0.4 (MIT, (c) 2025 Tran Ngoc Minh Hieu)", "new_wards": sorted(new_names.values()),
           "centers": centers(new_names.values()),
           "districts": districts}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(OUT, len(new_names), "phường mới;", sum(map(len, districts.values())), "phường cũ;", len(districts), "quận/huyện cũ")


if __name__ == "__main__":
    main(sys.argv[1])
