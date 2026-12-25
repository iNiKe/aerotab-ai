import asyncio
import json
from datetime import date

import httpx
import pytest
from mcp.client import Client

from aerotab import airports, mcp_server, navdata
from aerotab.airac import cycle_id, cycle_period
from aerotab.answers import plural
from aerotab.client import AeroTabClient

DAY = date(2026, 12, 24)
OLD = "aip-enr3-2612-" + "a" * 24 + ".json"
NEW = "aip-enr3-2613-" + "b" * 24 + ".json"
NEXT = "aip-enr3-2701-" + "c" * 24 + ".json"
SNAP = "ourairports-" + "d" * 24 + ".json"


def src(name, versioning="airac", capabilities=("airway",)):
    return {"name": name, "access": "public", "versioning": versioning, "coverage": name,
            "journal": "/updates/", "capabilities": list(capabilities)}  # fmt: skip


def segment(lower, frm="IVADA", to="DINOM", ident="A333"):
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": [[135.1, 48.5], [136.2, 48.8]]},
        "properties": {"kind": "airway", "ident": ident, "section": "ENR3.1.1",
                       "from": frm, "to": to, "lower": lower, "upper": "FL265", "distance_km": 90.4},
    }  # fmt: skip


def airport(ident, typ, lon, lat):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            "kind": "airport",
            "ident": ident,
            "icao": ident,
            "name": ident,
            "type": typ,
        },
    }


EDITION_2613 = {"source": "Garmin", "source_id": "garmin", "cycle": "2613", "status": "current",
                "valid_from": "2026-12-24", "valid_to": "2027-01-21"}  # fmt: skip
EDITION_2612 = {"source": "Garmin", "source_id": "garmin", "cycle": "2612", "status": "archived",
                "valid_from": "2026-11-26", "valid_to": "2026-12-24"}  # fmt: skip
POINT_AIRWAYS = [segment("FL095", "IVADA", f"PNT{n}", f"Z{n}") for n in range(7)]
TWINS = [segment("FL095", "ODEKA", "BIRBO", "B333"), segment("FL095", "ODEKA", "BIRBO", "W333")]
ROWS = {
    OLD: ("aip-enr3", "2612", [segment("FL095"), *TWINS, *POINT_AIRWAYS]),
    NEW: ("aip-enr3", "2613", [segment("FL105"), segment(None, "DINOM", "Chelyabinsk/"), *TWINS,
                               *POINT_AIRWAYS]),
    SNAP: ("ourairports", None, [
        airport("UUEE", "large_airport", 37.41, 55.97),
        airport("UUWW", "large_airport", 37.26, 55.59),
        airport("UUBW", "medium_airport", 38.15, 55.55),
    ]),
}  # fmt: skip


def handler(request):
    params, path = request.url.params, request.url.path
    if path == "/online/navdata.php" and params["file"] == "manifest.json":
        rel = [
            {"source": "aip-enr3", "cycle": "2612", "file": OLD, "count": 10,
             "effective_from": "2026-11-26", "effective_to": "2026-12-24"},
            {"source": "aip-enr3", "cycle": "2613", "file": NEW, "count": 11,
             "effective_from": "2026-12-24", "effective_to": "2027-01-21"},
            {"source": "aip-enr3", "cycle": "2701", "file": NEXT, "count": 11,
             "effective_from": "2027-01-21", "effective_to": "2027-02-18"},
            {"source": "ourairports", "cycle": None, "file": SNAP, "count": 3,
             "snapshot": "2026-12-23"},
        ]  # fmt: skip
        sources = {"aip-enr3": src("АИП России · ЦАИ"),
                   "ourairports": src("OurAirports", "snapshot", ("airport",))}  # fmt: skip
        return httpx.Response(200, json={"schema": 2, "sources": sources, "releases": rel})
    if path == "/online/navdata.php" and params["file"] in ROWS:
        source, cycle, features = ROWS[params["file"]]
        return httpx.Response(200, json={"type": "FeatureCollection", "source": source,
                                         "cycle": cycle, "features": features})  # fmt: skip
    if path == "/airport/search":
        hits = []
        if params["q"] == "SVO":
            hits = [
                {
                    "entity": "airport",
                    "icao": "SAAV",
                    "iata": "SFN",
                    "name": "Sauce Viejo",
                    "type": "medium_airport",
                    "url": "/airport/saav",
                    "codes": {"ID": "SVO"},
                }
            ]
        if "еремет" in params["q"] or params["q"] == "SVO":
            hits += [
                {"entity": "airport", "icao": "UH61", "name": "ШЕРЕМЕТЬЕВО", "type": "small_airport",
                 "url": "/airport/uh61", "codes": {"ID": "UH61"}},
                {"entity": "airport", "icao": "UUEE", "iata": "SVO", "name": "Шереметьево",
                 "type": "medium_airport", "url": "/airport/uuee",
                 "codes": {"ICAO": "UUEE", "IATA": "SVO"}},
            ]  # fmt: skip
        if params["q"] == "Simferopol":
            hits = [{"entity": "airport", "icao": "UKFF", "iata": "SIP", "name": "Simferopol International",
                     "type": "large_airport", "url": "/airport/ukff",
                     "codes": {"ICAO": "UKFF", "LOCAL": "URFF"}}]  # fmt: skip
        if params["q"] == "SIP":
            hits = [
                {"entity": "airport", "icao": "UKFF", "iata": "SIP", "name": "Simferopol International",
                 "type": "large_airport", "url": "/airport/ukff", "codes": {"ICAO": "UKFF"}},
                {"entity": "airport", "icao": "URFF", "iata": "SIP", "name": "Симферополь",
                 "type": "medium_airport", "url": "/airport/urff", "codes": {"ICAO": "URFF"}},
            ]  # fmt: skip
        return httpx.Response(200, json={"results": hits})
    if path == "/airport/map-card" and params["airport"] in ("UKFF", "URFF"):
        aip = params["airport"] == "URFF"
        edition = {
            "source": "АИП ЦАИ" if aip else "OurAirports",
            "cycle": "2613" if aip else None,
            "valid_from": "2026-12-24" if aip else None,
            "valid_to": "2027-01-21" if aip else None,
        }
        card = {
            "properties": {"icao": params["airport"], "iata": "SIP", "lat": 45.05, "lon": 33.98,
                           "AirportName": "Симферополь" if aip else "Simferopol International",
                           "source_label": "Справочник AeroTab", "catalog_url": "/airport/x"},
            "runways": [{"name": "01L / 19R", "length": 3702 if aip else None, "width": 60}],
            "communications": [],
            "editions": {"airport": [edition], "runways": [{"source": "Архив AeroTab (BRED)"}]},
        }  # fmt: skip
        return httpx.Response(200, json={"error": None, "return": card})
    if path == "/airport/map-card" and params["airport"] in ("UMMM", "UKOO", "UKCW"):
        bred = {
            "source": "Архив AeroTab (BRED)",
            "source_id": "aerotab_bred",
            "cycle": "1412",
            "status": "archived",
            "valid_from": "2014-11-13",
            "valid_to": "2014-12-11",
        }
        card = {
            "properties": {"icao": "UMMM", "AirportName": "Minsk 1 Airport", "lat": 53.86,
                           "lon": 27.54, "source_label": "Справочник AeroTab",
                           "catalog_url": "/airport/ummm"},
            "runways": [{"name": "12", "length": 2000, "width": 60},
                        {"name": "30", "length": 2000, "width": 60}],
            "communications": [{"comm_type": "TWR", "callsign": "MINSK", "freq": "118.100"}],
            "editions": {"airport": [{"source": "OurAirports"}],
                         "runways": [EDITION_2613 if params["airport"] == "UKCW" else bred],
                         "communications": [EDITION_2613 if params["airport"] == "UKOO" else bred]},
        }  # fmt: skip
        return httpx.Response(200, json={"error": None, "return": card})
    if path == "/airport/map-card" and params["airport"] == "UUEE":
        card = {
            "properties": {"icao": "UUEE", "iata": "SVO", "AirportName": "Шереметьево",
                           "lat": 55.97, "lon": 37.41, "elevation_ft": 630,
                           "source_label": "Справочник AeroTab", "catalog_url": "/airport/uuee",
                           "AIRAC": "2612"},
            "runways": [{"name": "06C / 24C", "length": 3552, "width": 60}],
            "communications": [
                {"comm_type": "APP", "callsign": "MOSCOW", "freq": "118.550"},
                {"comm_type": "TWR", "callsign": "SHEREMETYEVO", "freq": "129.000",
                 "reserve": True, "remark": "SECONDARY"},
            ],
            "editions": {"runways": [EDITION_2612], "communications": [EDITION_2612]},
        }  # fmt: skip
        return httpx.Response(200, json={"error": None, "return": card})
    return httpx.Response(404)


@pytest.fixture
def server(monkeypatch):
    client = AeroTabClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(mcp_server, "client", client)
    monkeypatch.setattr(airports, "today", lambda: DAY)
    monkeypatch.setattr(navdata, "today", lambda: DAY)
    yield mcp_server.mcp
    client.close()


def call(server, name, args, mode="2026-07-28"):
    async def run():
        async with Client(server, mode=mode) as c:
            return await c.call_tool(name, args)

    result = asyncio.run(run())
    text = result.content[0].text
    if result.is_error or not text.startswith("{"):
        return text, result.is_error
    return json.loads(text), False


def test_airac_cycle_arithmetic():
    assert cycle_id(date(2026, 12, 23)) == "2612"
    assert cycle_id(DAY) == "2613"
    assert cycle_id(date(2026, 1, 22)) == "2601"
    assert cycle_id(date(2027, 1, 21)) == "2701"
    assert cycle_period(DAY) == (DAY, date(2027, 1, 21))


@pytest.mark.parametrize("mode", ["legacy", "2026-07-28"])
def test_tool_contract_on_both_revisions(server, mode):
    async def run():
        async with Client(server, mode=mode) as c:
            return (await c.list_tools()).tools

    tools = asyncio.run(run())
    assert len(tools) == 8
    for tool in tools:
        assert tool.annotations.read_only_hint and not tool.annotations.destructive_hint
        assert len(tool.description) >= 200, tool.name
        assert any("а" <= ch <= "я" for ch in tool.title.lower()), tool.name


def test_airport_by_russian_name_names_stale_cycle_first(server):
    data, error = call(server, "airport_info", {"airport": "Шереметьево"})
    assert not error
    first, second = data["summary"].split("\n")[:2]
    assert first.startswith(
        "⚠ Устаревшие данные: полосы, частоты (Garmin, цикл 2612, по 23.12.2026)"
    )
    assert "2613" in first
    assert second.startswith("Шереметьево (UUEE, SVO): ВПП — 06C / 24C 3552×60 м")
    assert "UH61" in data["warnings"][1]
    assert "не для принятия решений о текущем полёте" in data["notice"]
    assert data["data"]["elevation_m"] == 192
    assert "частот: 2, из них резервных 1" in second
    reserve = data["data"]["communications"][1]
    assert (reserve["reserve"], reserve["remark"]) == (True, "SECONDARY")
    assert data["data"]["communications"][0]["reserve"] is None, "absent field stays unknown"
    assert data["links"]["карточка"] == "https://aerotab.ru/airport/uuee"


def test_iata_code_wins_over_name_match(server):
    data, _ = call(server, "airport_info", {"airport": "SVO"}, mode="legacy")
    assert "(UUEE, SVO)" in data["summary"]
    assert not any("нашлись и другие" in w for w in data["warnings"]), (
        "an exact code lists no noise"
    )


def test_cyrillic_airway_and_default_comparison(server):
    info, _ = call(server, "airway_info", {"airway": "А333"})
    assert info["summary"].startswith(
        "⚠ В выпуске AeroTab у 1 из 2 участков нет эшелона или длины (DINOM – Chelyabinsk/)"
    )
    assert (
        "Трасса A333, АИП ENR 3, цикл 2613: 2 участка: IVADA – DINOM – Chelyabinsk/"
        in info["summary"]
    )
    assert "Имена точек обрезаны в выпуске AeroTab: Chelyabinsk/" in info["warnings"][1]
    assert info["sources"][0]["status"] == "действует"
    changes, _ = call(server, "airway_changes", {"airway": "А333"})
    assert not changes["summary"].startswith("⚠"), "the older cycle was chosen on purpose"
    assert [(n["part"], n["cycle"], n["status"]) for n in changes["sources"]] == [
        ("исходный цикл", "2612", "устарел"),
        ("новый цикл", "2613", "действует"),
    ]
    assert "2612 → 2613: изменённых участков — 2 (добавлено 1, изменено 1)" in changes["summary"]
    assert changes["data"][1]["fields"]["lower"] == {"before": "FL095", "after": "FL105"}
    assert (
        "органов ОВД, частот, путевых углов и примечаний этот инструмент не видит"
        in changes["summary"]
    )
    assert changes["links"]["журнал изменений"] == (
        "https://aerotab.ru/updates/?cycle=2613&q=A333#airac-results"
    )
    everything, _ = call(server, "airway_changes", {})
    assert everything["summary"].startswith(
        "АИП ENR 3, циклы 2612 → 2613: изменённых трасс — 1, схем ожидания — 0"
    )
    assert everything["data"] == [
        {
            "object": "A333",
            "kind": "трасса",
            "change": "изменена",
            "records_before": 1,
            "records_after": 2,
        }
    ]


def test_old_cycle_is_named_stale(server):
    data, _ = call(server, "airway_info", {"airway": "A333", "cycle": "2612"})
    assert data["summary"].startswith(
        "⚠ Устаревшие данные: трасса A333 (АИП России · ЦАИ, цикл 2612"
    )


def test_nearby_sorted_by_distance(server):
    data, _ = call(server, "airports_near", {"place": "SVO", "radius_km": 80})
    assert [row["ident"] for row in data["data"]] == ["UUEE", "UUWW", "UUBW"]
    assert data["sources"][0]["status"] == "снимок"


def test_point_lookup_and_refusals_say_what_to_do(server):
    point, _ = call(server, "find_navdata", {"query": "IVADA"})
    assert point["data"]["points"][0] == {
        "point": "IVADA",
        "airways": ["A333", "Z0", "Z1", "Z2", "Z3", "Z4", "Z5", "Z6"],
        "lat": 48.5,
        "lon": 135.1,
    }
    missing, error = call(server, "airway_info", {"airway": "A33"})
    assert error and "Трассы A33 нет в АИП ENR 3. Похожие: A333." in missing
    unknown, error = call(server, "airport_info", {"airport": "ZZZZQ"})
    assert error and "дайте код ИКАО" in unknown


def test_airac_status_and_guide(server):
    status, _ = call(server, "airac_status", {})
    first, second = status["summary"].split("\n")
    assert first == (
        "⚠ Карточки аэродромов (полосы, частоты) пока по циклу 2612, а не по действующему 2613; "
        "цикл каждой карточки — в ответе airport_info."
    )
    assert second.startswith("Сейчас действует цикл AIRAC 2613: с 24.12.2026 по 20.01.2027")
    assert second.endswith(
        "Следующий цикл уже опубликован: АИП России · ЦАИ — цикл 2701, с 21.01.2027."
    )
    aip = next(s for s in status["sources"] if s["part"] == "aip-enr3")
    assert (aip["cycle"], aip["status"]) == ("2613", "действует")
    text, _ = call(server, "guide", {"topic": "нет такой"})
    assert "Есть: начало, источники, airac, ограничения, примеры" in text


def test_cyrillic_letter_with_two_readings_is_not_chosen_silently(server):
    text, error = call(server, "airway_info", {"airway": "В333"})
    assert error and "«В333» можно прочитать как B333 или W333" in text


def test_twin_card_with_aip_data_wins_and_the_other_is_named(server):
    data, _ = call(server, "airport_info", {"airport": "SIP"})
    assert "Симферополь (URFF, SIP)" in data["summary"]
    assert any("Simferopol International (UKFF, OurAirports)" in w for w in data["warnings"])
    assert not any("нашлись и другие" in w for w in data["warnings"]), (
        "an exact code lists no noise"
    )


def test_reversed_or_equal_cycles_are_refused(server):
    for args in (
        {"from_cycle": "2613", "to_cycle": "2612"},
        {"from_cycle": "2612", "to_cycle": "2612"},
    ):
        text, error = call(server, "airway_changes", args)
        assert error and "Сравнение идёт от раннего цикла к позднему" in text


def test_http_accepts_browser_origin_and_rejects_foreign_host(server):
    from starlette.testclient import TestClient

    app = mcp_server.http_app("/mcp", ["aerotab.ru"])
    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                       "clientInfo": {"name": "t", "version": "0"}}}  # fmt: skip
    headers = {"Accept": "application/json, text/event-stream", "Origin": "https://claude.ai"}
    with TestClient(app, base_url="https://aerotab.ru") as http:
        assert http.post("/mcp", json=body, headers=headers).status_code == 200
        foreign = http.post("/mcp", json=body, headers={**headers, "Host": "evil.example"})
        assert foreign.status_code == 421


def test_twin_found_by_local_code_and_undated_archive_named(server):
    data, _ = call(server, "airport_info", {"airport": "Simferopol"})
    assert "Симферополь (URFF, SIP)" in data["summary"]
    assert data["summary"].startswith(
        "⚠ Данные из архива без даты выпуска: полосы (Архив AeroTab (BRED))"
    )


def test_archive_2014_runways_and_frequencies_are_not_shown_as_current(server):
    data, _ = call(server, "airport_info", {"airport": "UMMM"})
    assert data["summary"].endswith(
        "Minsk 1 Airport (UMMM): ВПП и частоты — только архив AeroTab 2014, "
        "не для навигации (в data.archive_2014)."
    )
    assert "runways" not in data["data"] and "communications" not in data["data"]
    archive = data["data"]["archive_2014"]
    assert [r["name"] for r in archive["runways"]] == ["12", "30"]
    assert archive["communications"][0]["frequency_mhz"] == 118.1
    mixed, _ = call(server, "airport_info", {"airport": "UKOO"})
    assert mixed["summary"].endswith(
        "ВПП — только архив AeroTab 2014, не для навигации (в data.archive_2014); частот: 1."
    )
    assert mixed["data"]["communications"] and "runways" in mixed["data"]["archive_2014"]
    radio, _ = call(server, "airport_info", {"airport": "UKCW"})
    assert radio["summary"].endswith(
        "ВПП — 12 2000×60 м; 30 2000×60 м; частоты — только архив AeroTab 2014, "
        "не для навигации (в data.archive_2014)."
    )


def test_russian_count_forms():
    forms = ("участок", "участка", "участков")
    assert [plural(n, *forms) for n in (1, 2, 4, 5, 11, 12, 14, 21, 22, 25, 111, 112)] == [
        "участок", "участка", "участка", "участков", "участков", "участков", "участков",
        "участок", "участка", "участков", "участков", "участков",
    ]  # fmt: skip


def test_point_summary_lists_every_airway_and_counts_hidden_points(server):
    data, _ = call(server, "find_navdata", {"query": "IVADA"})
    assert "IVADA (трассы A333, Z0, Z1, Z2, Z3, Z4, Z5, Z6)" in data["summary"]
    more, _ = call(server, "find_navdata", {"query": "PNT"})
    assert "и ещё 2 точки — в data" in more["summary"]
