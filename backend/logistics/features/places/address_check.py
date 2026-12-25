from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from logistics.features.places import geo_quality

_DATA = Path(__file__).resolve().parent / "data" / "hcm_wards_2025.json"
_KINDS = ("phuong", "xa", "thi tran", "dac khu", "quan", "huyen", "thi xa", "thanh pho")
_SHORT = {"phuong": ("p", "f", "ph"), "xa": ("x",), "thi tran": ("tt",), "quan": ("q",), "huyen": ("h",),
          "thi xa": ("tx",), "thanh pho": ("tp",), "dac khu": ()}
_DISTRICT_ALIASES = {"thanh pho thu duc": ("quan 2", "quan 9", "quan thu duc")}


def plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _split_kind(plain: str) -> Tuple[str, str]:
    kind = next((k for k in _KINDS if plain.startswith(k + " ")), "")
    return kind, plain[len(kind):].strip()


def _patterns(name: str) -> Tuple[List[str], str]:
    kind, bare = _split_kind(plain(name))
    if bare.isdigit():
        bare = str(int(bare))
        forms = {f"{p} {n}" for p in (kind, *_SHORT.get(kind, ())) for n in (bare, bare.zfill(2))}
        forms |= {f"{p}{n}" for p in _SHORT.get(kind, ()) for n in (bare, bare.zfill(2))}
        return sorted(forms), ""
    return [f"{p} {bare}" for p in (kind, *_SHORT.get(kind, ())) if p], bare


def _find(text: str, forms) -> int:
    return max((m.start() for f in forms if f for m in re.finditer(rf"(?<![a-z0-9]){re.escape(f)}(?![a-z0-9])", text)), default=-1)


@lru_cache(maxsize=1)
def _data() -> Optional[Dict[str, Any]]:
    if not _DATA.is_file():
        return None
    raw = json.loads(_DATA.read_text(encoding="utf-8"))
    districts = []
    for name, wards in raw["districts"].items():
        forms, bare = _patterns(name)
        for alias in _DISTRICT_ALIASES.get(plain(name), ()):
            forms = [*forms, *_patterns(alias)[0]]
        districts.append({"name": name, "forms": forms, "bare": bare, "new": set().union(*map(set, wards.values())),
                          "wards": [(w, *_patterns(w), set(new)) for w, new in wards.items()]})
    return {"districts": districts, "new_wards": [(w, *_patterns(w)) for w in raw["new_wards"]], "centers": raw["centers"]}


def gazetteer() -> List[Tuple[str, str, List[float]]]:
    data = _data()
    if not data:
        return []
    centers = data["centers"]
    out = [(w[0], "Giữa phường, chỉnh lại trên bản đồ", centers[w[0]]) for w in data["new_wards"] if w[0] in centers]
    for d in data["districts"]:
        for w in d["wards"]:
            now = sorted(w[3])[0]
            if now not in centers:
                continue
            out.append((f"{w[0]}, {d['name']}", f"Nay là {' hoặc '.join(sorted(w[3]))}", centers[now]))
    return out


def _read(address: str) -> Optional[Tuple[str, Set[str], Set[str]]]:
    data, text = _data(), plain(address)
    found = [(pos, d) for d in data["districts"] if (pos := _find(text, d["forms"])) >= 0]
    if not found:
        tail = plain(address.partition(",")[2])
        found = [(pos, d) for d in data["districts"] if (pos := _find(tail, [d["bare"]])) >= 0]
        text = tail if found else text
    if found:
        pos, district = max(found, key=lambda f: f[0])
        before = text[:pos] or text
        hits = [w for w in district["wards"] if _find(before, w[1]) >= 0]
        if not hits:
            tail = plain(address.partition(",")[2])
            hits = [w for w in district["wards"] if w[2] and w[2] != district["bare"] and _find(tail, [w[2]]) >= 0]
        if hits:
            ward = max(hits, key=lambda w: len(w[2]) or len(w[1][0]))
            return f"{ward[0]}, {district['name']}", ward[3], district["new"]
        return district["name"], district["new"], district["new"]
    new = [w for w in data["new_wards"] if _find(text, w[1]) >= 0]
    old = [(w, d) for d in data["districts"] for w in d["wards"] if w[2] and _find(text, w[1]) >= 0]
    if not new and not old:
        return None
    longest = max([len(w[2]) for w in new] + [len(w[2]) for w, _ in old])
    new, old = [w for w in new if len(w[2]) == longest], [(w, d) for w, d in old if len(w[2]) == longest]
    match = {w[0] for w in new}.union(*(w[3] for w, _ in old))
    label = new[0][0] if new else old[0][0][0]
    return label, match, set().union(match, *(d["new"] for _, d in old))


def check(address: str, lat: float, lng: float) -> Dict[str, Any]:
    result = {"status": None, "note": None, "commune": None}
    geo = geo_quality.check_delivery_point(lat, lng)
    if _data() is None or not geo.ok or not geo.commune or geo.province != "Hồ Chí Minh":
        return result
    result["commune"] = geo.commune
    got = _read(address or "")
    here = plain(geo.commune)
    if got is None:
        return {**result, "status": "unsure", "note": f"Địa chỉ không nêu phường/quận; vị trí đang ở {geo.commune}"}
    label, match, near = got
    if here in {plain(w) for w in match}:
        return {**result, "status": "ok"}
    now = " hoặc ".join(sorted(match)) if len(match) <= 3 else None
    moved = f" (nay là {now})" if now and plain(now) not in plain(label) else ""
    text = f"Địa chỉ ghi {label}{moved} nhưng vị trí ở {geo.commune}"
    return {**result, "status": "unsure" if here in {plain(w) for w in near} else "mismatch", "note": text}
