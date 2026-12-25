import pytest

from logistics.features.places import place_search

API = "/ext/api"


def photon(*items):
    return {"features": [{"geometry": {"coordinates": [lng, lat]}, "properties": props} for lat, lng, props in items]}


@pytest.fixture(autouse=True)
def network(monkeypatch):
    place_search.remote.cache_clear()
    state = {"asked": [], "answer": photon()}

    def fake(query):
        state["asked"].append(query)
        answer = state["answer"]
        if isinstance(answer, Exception):
            raise answer
        return answer(query) if callable(answer) else answer
    monkeypatch.setattr(place_search, "_fetch", fake)
    return state


def names(q):
    return [p["name"] for p in place_search.suggest(q)["results"]]


def test_wards_are_suggested_without_network(network):
    network["answer"] = OSError("mất mạng")
    got = place_search.suggest("sai gon")
    assert got["results"][0]["name"] == "Phường Sài Gòn" and got["online"] is False
    assert abs(got["results"][0]["lat"] - 10.777) < 0.01


def test_whole_words_win_over_prefixes(network):
    assert all(n.endswith("Quận 1") for n in names("quận 1")[:5])


def test_full_address_offline_still_offers_its_ward(network):
    network["answer"] = OSError("mất mạng")
    assert names("12 Lê Lợi, Phường Bến Nghé, Quận 1")[0] == "Phường Bến Nghé, Quận 1"


def test_old_ward_name_leads_to_the_new_ward(network):
    first = place_search.suggest("bến nghé")["results"][0]
    assert first["name"] == "Phường Bến Nghé, Quận 1" and "Phường Sài Gòn" in first["detail"]


def test_street_results_come_first_with_todays_ward(network):
    network["answer"] = photon((10.7745, 106.7015, {"housenumber": "12", "street": "Lê Lợi", "osm_key": "building"}),
                               (10.823, 106.687, {"name": "Lê Lợi", "osm_key": "highway"}))
    got = place_search.suggest("12 lê lợi")["results"]
    assert [p["name"] for p in got] == ["12 Lê Lợi", "Lê Lợi"]
    assert got[0]["detail"] == "Phường Sài Gòn" and got[0]["exact"] is True


def test_full_address_is_retried_without_ward_and_district(network):
    street = photon((10.7745, 106.7015, {"name": "Lê Lợi"}), (10.823, 106.687, {"name": "Lê Lợi"}))
    network["answer"] = lambda q: street if "Quận" not in q else photon()
    got = place_search.suggest("12 Lê Lợi, Phường Bến Nghé, Quận 1")["results"]
    assert network["asked"] == ["12 Lê Lợi, Phường Bến Nghé, Quận 1", "12 Lê Lợi"]
    assert got[0]["detail"] == "Phường Sài Gòn"


def test_places_outside_the_service_area_are_dropped(network):
    network["answer"] = photon((21.03, 105.85, {"name": "Lê Lợi"}))
    assert "Lê Lợi" not in names("lê lợi")


def test_api_needs_login_and_describes_a_picked_point(client, world):
    assert client.get(f"{API}/places/suggest", params={"q": "sài gòn"}).status_code == 401
    r = client.get(f"{API}/places/suggest", params={"q": "sài gòn"}, headers=world["kh1"])
    assert r.status_code == 200 and r.json()["results"]
    r = client.get(f"{API}/places/at", params={"lat": 10.7769, "lng": 106.7009}, headers=world["kh1"]).json()
    assert r == {"ok": True, "commune": "Phường Sài Gòn", "message": None}
    river = client.get(f"{API}/places/at", params={"lat": 10.7702, "lng": 106.7085}, headers=world["kh1"]).json()
    assert river["ok"] is False and river["message"]


def test_monitor_tells_the_vehicle_type(client, world):
    from operations import order, start
    start(client, world, "ship1", [order(client, world, 0.01)])
    assert client.get(f"{API}/monitor", headers=world["nv1"]).json()[0]["vehicle_type"] == "VAN"
