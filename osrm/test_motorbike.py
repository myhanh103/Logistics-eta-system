import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROADS = {
    "duong_thuong": ({"highway": "residential"}, True, True),
    "hem_hep": ({"highway": "service", "service": "alley", "width": "1.2"}, False, True),
    "loi_xe_may": ({"highway": "path", "motorcycle": "yes"}, False, True),
    "loi_di_bo": ({"highway": "footway"}, False, False),
    "cao_toc": ({"highway": "motorway"}, True, False),
    "cam_xe_may": ({"highway": "primary", "motorcycle": "no"}, True, False),
    "cam_o_to": ({"highway": "tertiary", "motorcar": "no"}, False, True),
}


def osm() -> str:
    nodes, ways = [], []
    for i, (tags, _, _) in enumerate(ROADS.values()):
        lat = 10.70 + i * 0.05
        for k in range(12):
            nodes.append(f'<node id="{i * 100 + k + 1}" version="1" lat="{lat}" lon="{106.70 + k * 0.001}"/>')
        refs = "".join(f'<nd ref="{i * 100 + k + 1}"/>' for k in range(12))
        ways.append(f'<way id="{i + 1}" version="1">{refs}' + "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items()) + "</way>")
    return '<?xml version="1.0"?><osm version="0.6">' + "".join(nodes + ways) + "</osm>"


def reachable(bin_dir: Path, profile: Path, port: int, work: Path) -> dict:
    data = work / f"{profile.stem}.osm"
    data.write_text(osm(), encoding="utf-8")
    base = work / profile.stem
    for cmd in ([bin_dir / "osrm-extract", "-p", profile, data], [bin_dir / "osrm-partition", f"{base}.osrm"],
                [bin_dir / "osrm-customize", f"{base}.osrm"]):
        out = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=profile.parent)
        assert out.returncode == 0, out.stdout + out.stderr
    server = subprocess.Popen([str(bin_dir / "osrm-routed"), "--algorithm", "mld", "-p", str(port), f"{base}.osrm"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(2)
        got = {}
        for i, name in enumerate(ROADS):
            lat = 10.70 + i * 0.05
            url = f"http://127.0.0.1:{port}/route/v1/driving/106.70,{lat};106.711,{lat}?overview=false&radiuses=50;50"
            try:
                got[name] = json.load(urllib.request.urlopen(url, timeout=5))["code"] == "Ok"
            except urllib.error.HTTPError:
                got[name] = False
        return got
    finally:
        server.kill()


if __name__ == "__main__":
    bin_dir, profiles = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "profiles"
        shutil.copytree(profiles, work)
        shutil.copy(Path(__file__).with_name("motorbike.lua"), work)
        car, bike = (reachable(bin_dir, work / f"{p}.lua", port, Path(tmp)) for p, port in (("car", 5051), ("motorbike", 5052)))
    bad = [n for n, (_, c, m) in ROADS.items() if (car[n], bike[n]) != (c, m)]
    for n in ROADS:
        print(f"{n:14} ô tô={car[n]!s:6} xe máy={bike[n]!s:6}{'  SAI' if n in bad else ''}")
    sys.exit(bool(bad))
