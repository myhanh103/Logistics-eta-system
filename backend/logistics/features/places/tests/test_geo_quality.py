import pytest

from logistics.features.places import geo_quality as G

API = "/ext/api"
BEN_THANH = (10.7725, 106.6980)
SAIGON_RIVER = (10.773803, 106.70838)
HOAN_KIEM = (21.0285, 105.8542)


@pytest.fixture(autouse=True)
def _geo_on(monkeypatch):
    monkeypatch.setenv("EXT_GEO_CHECK", "1")
    monkeypatch.delenv("EXT_SERVICE_PROVINCES", raising=False)
    monkeypatch.delenv("EXT_GEO_DATA_PATH", raising=False)


def test_data_file_is_shipped():
    assert G.enabled(), f"thiếu {G.data_path()}"


def test_land_point_is_accepted_with_admin_names():
    r = G.check_delivery_point(*BEN_THANH)
    assert r.ok and r.detailed and r.province == "Hồ Chí Minh" and r.commune == "Phường Bến Thành"


def test_river_point_is_rejected():
    r = G.check_delivery_point(*SAIGON_RIVER)
    assert not r.ok and r.reason == "in_water" and "mặt nước" in r.message


@pytest.mark.parametrize("lat,lng", [(0.0, 0.0), (-10.7725, 106.6980), (1.07725, 106.6980), (10.7725, 10.6980),
                                     (10.20, 107.20)])
def test_typo_and_offshore_points_are_rejected(lat, lng):
    assert not G.check_delivery_point(lat, lng).ok


def test_other_province_ok_by_default_rejected_with_service_area(monkeypatch):
    r = G.check_delivery_point(*HOAN_KIEM)
    assert r.ok and not r.detailed and "Hà Nội" in r.province
    monkeypatch.setenv("EXT_SERVICE_PROVINCES", "Hồ Chí Minh")
    r = G.check_delivery_point(*HOAN_KIEM)
    assert not r.ok and r.reason == "outside_service_area" and "Hà Nội" in r.message
    assert G.check_delivery_point(*BEN_THANH).ok


def test_disabled_or_missing_data_keeps_old_behaviour(monkeypatch, tmp_path):
    monkeypatch.setenv("EXT_GEO_CHECK", "0")
    assert G.check_delivery_point(*SAIGON_RIVER).ok
    monkeypatch.setenv("EXT_GEO_CHECK", "1")
    monkeypatch.setenv("EXT_GEO_DATA_PATH", str(tmp_path / "none.sqlite"))
    assert G.check_delivery_point(*SAIGON_RIVER).ok
    assert not G.check_delivery_point(0.0, 0.0).ok


def test_order_api_rejects_river_point_on_create_and_update(client, world):
    body = {"items": [{"item_name": "Hàng A", "quantity": 1}], "delivery_address": "Quận 1"}
    r = client.post(f"{API}/orders", headers=world["kh1"], json={**body, "lat": SAIGON_RIVER[0], "lng": SAIGON_RIVER[1]})
    assert r.status_code == 422 and "mặt nước" in r.text
    ok = client.post(f"{API}/orders", headers=world["kh1"], json={**body, "lat": BEN_THANH[0], "lng": BEN_THANH[1]})
    assert ok.status_code == 201, ok.text
    oid = ok.json()["order_id"]
    r = client.put(f"{API}/orders/{oid}", headers=world["kh1"], json={"lat": SAIGON_RIVER[0], "lng": SAIGON_RIVER[1]})
    assert r.status_code == 422
    assert client.get(f"{API}/orders/{oid}", headers=world["kh1"]).json()["lat"] == BEN_THANH[0]
