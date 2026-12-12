import asyncio
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from aerotab.api import app, sdk
from aerotab.client import AeroTabClient, AeroTabError

OLD_FILE = "aip-enr3-2612-" + "a" * 24 + ".json"
NEW_FILE = "aip-enr3-2613-" + "b" * 24 + ".json"
PRIVATE_FILE = "garmin-2613-" + "c" * 24 + ".json"
SNAPSHOT_FILE = "ourairports-" + "d" * 24 + ".json"


def source(name, access="public", versioning="airac", capabilities=None):
    return {
        "name": name,
        "access": access,
        "versioning": versioning,
        "coverage": name,
        "journal": "/updates/",
        "capabilities": capabilities or ["airway"],
    }


def release(source_id, cycle, filename, start, end):
    return {
        "source": source_id,
        "cycle": cycle,
        "file": filename,
        "count": 1,
        "effective_from": start,
        "effective_to": end,
    }


def feature(lower):
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": [[135.1, 48.5], [136.2, 48.8]]},
        "properties": {
            "kind": "airway",
            "ident": "A333",
            "from": "IVADA",
            "to": "Khabarovsk/Novy",
            "section": "ENR3.1.1",
            "lower": lower,
        },
    }


@pytest.fixture
def upstream():
    requests = []

    def handler(request):
        requests.append((request.url.path, dict(request.url.params)))
        params = request.url.params
        if request.url.path == "/online/navdata.php":
            file = params["file"]
            if file == "manifest.json":
                return httpx.Response(
                    200,
                    json={
                        "schema": 2,
                        "sources": {
                            "aip-enr3": source("AIP Russia"),
                            "ourairports": source(
                                "OurAirports", versioning="snapshot", capabilities=["airport"]
                            ),
                            "garmin": source("Garmin aera", access="session"),
                        },
                        "releases": [
                            release("aip-enr3", "2612", OLD_FILE, "2026-11-26", "2026-12-24"),
                            release("aip-enr3", "2613", NEW_FILE, "2026-12-24", "2027-01-21"),
                            release("garmin", "2613", PRIVATE_FILE, "2026-12-24", "2027-01-21"),
                            {
                                "source": "ourairports",
                                "cycle": None,
                                "file": SNAPSHOT_FILE,
                                "snapshot": "2026-12-11",
                                "count": 1,
                            },
                        ],
                    },
                )
            if file in (OLD_FILE, NEW_FILE):
                old = file == OLD_FILE
                return httpx.Response(
                    200,
                    json={
                        "type": "FeatureCollection",
                        "source": "aip-enr3",
                        "cycle": "2612" if old else "2613",
                        "features": [feature("FL095" if old else "FL105")],
                    },
                )
        if request.url.path == "/airport/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"entity": "navaid", "icao": "EGLL", "name": "Fixture"},
                        {
                            "entity": "airport",
                            "icao": "EGLL",
                            "name": "Heathrow",
                            "url": "/airport/heathrow-egll",
                        },
                    ]
                },
            )
        if request.url.path == "/airport/map-card" and params.get("airport") == "EGLL":
            return httpx.Response(
                200,
                json={
                    "error": None,
                    "return": {
                        "properties": {
                            "icao": "EGLL",
                            "AirportName": "Heathrow",
                            "lat": 51.47,
                            "lon": -0.46,
                            "source_label": "AeroTab directory",
                            "catalog_url": "/airport/heathrow-egll",
                            "AIRAC": "Выпуск неизвестен",
                        },
                        "runways": [
                            {"name": "09L / 27R", "length": 3902, "width": 50, "bearing": 91}
                        ],
                        "communications": [{"comm_type": "TWR", "freq": "118.5"}],
                    },
                },
            )
        return httpx.Response(404)

    with AeroTabClient(transport=httpx.MockTransport(handler)) as client:
        yield client, requests


def test_utc_rollover_and_cached_snapshot(upstream):
    client, requests = upstream
    old = client.search_features("aip-enr3", "A333 IVADA", at=date(2026, 12, 23))
    new = client.search_features("aip-enr3", "A333", at=date(2026, 12, 24), kind="airway")
    repeated = client.search_features("aip-enr3", "A333", cycle="2613")
    assert old.release.cycle == "2612"
    assert new.release.cycle == "2613"
    assert new.results[0].properties["lower"] == "FL105"
    assert repeated.data_url == new.data_url
    assert sum(params.get("file") == NEW_FILE for _, params in requests) == 1
    assert sum(params.get("file") == "manifest.json" for _, params in requests) == 1


def test_archived_selection_does_not_fall_back(upstream):
    client, requests = upstream
    with pytest.raises(AeroTabError, match="No published release") as result:
        client.search_features("aip-enr3", "A333", at=date(2026, 10, 1))
    assert result.value.status == 404
    assert all(params.get("file") == "manifest.json" for _, params in requests)


def test_consistent_restrictions(upstream):
    client, requests = upstream
    with pytest.raises(AeroTabError) as result:
        client.search_features("garmin", "EGLL", cycle="2613")
    assert result.value.code == "restricted_source"
    with pytest.raises(AeroTabError, match="rolling snapshot"):
        client.search_features("ourairports", "EGLL", at=date(2026, 12, 11))
    assert all(params.get("file") != PRIVATE_FILE for _, params in requests)


def test_airway_comparison_returns_field_values(upstream):
    client, _ = upstream
    result = client.compare_airway("A333", "2612", "2613")
    assert result.total == 1
    assert result.results[0].segment.from_fix == "IVADA"
    lower = result.results[0].fields["lower"]
    assert (lower.before, lower.after) == ("FL095", "FL105")


def test_airport_units_and_source(upstream):
    client, requests = upstream
    hits = client.search_airports("LHR")
    assert [hit.icao for hit in hits.results] == ["EGLL"]
    card = client.airport("egll")
    assert card.runways[0].length_m == 3902
    assert card.communications[0].frequency_mhz == 118.5
    assert card.catalog_url == "https://aerotab.ru/airport/heathrow-egll"
    assert requests[-1][1] == {"airport": "EGLL"}


def test_rest_data_and_errors(upstream):
    client, _ = upstream

    async def request_api():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            catalog = await http.get("/v1/catalog")
            assert catalog.json()["schema"] == 2
            blocked = await http.get("/v1/features", params={"source": "garmin", "q": "EGLL"})
            assert blocked.status_code == 403
            assert blocked.json()["error"]["code"] == "restricted_source"
            compare = await http.get("/v1/airways/A333/changes?from_cycle=2612&to_cycle=2613")
            assert compare.json()["results"][0]["fields"]["lower"]["after"] == "FL105"

    app.dependency_overrides[sdk] = lambda: client
    try:
        asyncio.run(request_api())
    finally:
        app.dependency_overrides.pop(sdk, None)


def test_published_openapi_matches_application():
    assert json.loads(Path("openapi.json").read_text()) == app.openapi()
