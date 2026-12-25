from __future__ import annotations

import json
import logging
import os
import re
import urllib.parse
import urllib.request
from functools import lru_cache
from typing import Any, Dict, List

from logistics.features.places import address_check, geo_quality

logger = logging.getLogger("logistics")
_BBOX = "106.3,10.3,107.6,11.55"
_CENTER = (10.7769, 106.7009)
_AREA = re.compile(r"^(phường|p\.?\s*\d|p\.|xã|thị trấn|quận|q\.?\s*\d|q\.|huyện|tp|thành phố|thị xã|việt nam|hcm)", re.I)
MAX_RESULTS = 7


def _url() -> str:
    return os.environ.get("PLACE_SEARCH_URL", "https://photon.komoot.io").strip().rstrip("/")


def _fetch(query: str) -> Dict[str, Any]:
    params = urllib.parse.urlencode({"q": query, "limit": 6, "bbox": _BBOX, "lat": _CENTER[0], "lon": _CENTER[1]})
    request = urllib.request.Request(f"{_url()}/api?{params}", headers={
        "User-Agent": "LogisticsETA-StudentProject/1.0 (github.com/huynhtanphat6778/Logistics-eta-system)"})
    with urllib.request.urlopen(request, timeout=4) as response:
        return json.load(response)


@lru_cache(maxsize=500)
def remote(query: str) -> List[Dict[str, Any]]:
    out = []
    for f in _fetch(query).get("features", []):
        lng, lat = f["geometry"]["coordinates"][:2]
        p = f["properties"]
        name = p.get("name") or " ".join(x for x in (p.get("housenumber"), p.get("street")) if x)
        here = geo_quality.check_delivery_point(lat, lng)
        if name and here.commune:
            street = p.get("street") if p.get("name") else None
            out.append({"name": name, "detail": ", ".join(x for x in (street, here.commune) if x), "lat": lat, "lng": lng, "exact": True})
    return out


def _wards(query: str) -> List[Dict[str, Any]]:
    data = address_check.gazetteer()
    text = address_check.plain(query)
    if len(text) < 2 or not data:
        return []
    hits = []
    for label, detail, place in data:
        words = address_check.plain(label)
        bare = re.sub(r"^(phuong|xa|dac khu|thi tran) ", "", words)
        if f" {text}" in f" {words}":
            whole = f" {text} " in f" {words} "
            hits.append((not whole, not (bare.startswith(text) or words.startswith(text)), len(label), label, detail, place))
    return [{"name": label, "detail": detail, "lat": lat, "lng": lng, "exact": False}
            for *_, label, detail, (lat, lng) in sorted(hits)]


def suggest(query: str) -> Dict[str, Any]:
    query = " ".join(query.split())
    found, online = [], _url() != "0"
    if online and len(query) >= 3:
        try:
            found = remote(query)
            street = ", ".join(part for part in query.split(", ") if not _AREA.match(part.strip()))
            if not found and len(street) >= 3 and street != query:
                found = remote(street)
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("Không gọi được dịch vụ gợi ý địa điểm: %s", exc)
            online = False
    if "," in query:
        rank = {"ok": 0, "unsure": 1, None: 1, "mismatch": 2}
        found = sorted(found, key=lambda p: rank[address_check.check(query, p["lat"], p["lng"])["status"]])
    wards = _wards(query) or next((w for part in query.split(",")[1:] if _AREA.match(part.strip()) and (w := _wards(part))), [])
    keep = max(MAX_RESULTS - len(found), 2)
    return {"results": (found[: MAX_RESULTS - min(len(wards), keep)] + wards[:keep])[:MAX_RESULTS], "online": online}
