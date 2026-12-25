"""Aerodrome answers: resolve a code or name, show the card, list aerodromes near a point."""

import re
from math import asin, cos, radians, sin, sqrt

from .answers import Answer, SourceNote, answer, note, release_note, today
from .client import AeroTabClient, AeroTabError
from .models import AirportCard, AirportHit

CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)
ICAO4 = re.compile(r"[A-Z]{4}")
TYPE_RANK = {
    "large_airport": 0,
    "medium_airport": 1,
    "small_airport": 2,
    "seaplane_base": 3,
    "heliport": 4,
}
ARCHIVE = "aerotab_bred"
ARCHIVE_ONLY = "только архив AeroTab 2014, не для навигации (в data.archive_2014)"
SECTIONS = {
    "airport": "аэродром",
    "runways": "полосы",
    "communications": "частоты",
    "procedures": "процедуры",
}
TYPES_RU = {
    "large_airport": "крупный аэропорт",
    "medium_airport": "аэропорт",
    "small_airport": "аэродром",
    "seaplane_base": "гидроаэродром",
    "heliport": "вертодром",
    "closed": "закрыт",
}


def _rank(hit: AirportHit, query: str) -> tuple[int, int, int]:
    codes = {hit.icao.upper(), *(value.upper() for value in hit.codes.values())}
    exact = (
        0
        if hit.icao.upper() == query
        else 1
        if (hit.iata or "").upper() == query
        else 2
        if query in codes
        else 3
    )
    return exact, TYPE_RANK.get(hit.type or "", 5), 0 if hit.iata else 1


def find(client: AeroTabClient, query: str, limit: int = 10) -> list[AirportHit]:
    """Search the directory and order hits: exact code, then larger aerodromes first."""
    text = query.strip()
    lang = "ru" if CYRILLIC.search(text) else "en"
    hits = client.search_airports(text, lang=lang, limit=max(limit, 10)).results
    return sorted(hits, key=lambda hit: _rank(hit, text.upper()))[:limit]


def _aip_backed(card: AirportCard) -> tuple[int, int]:
    aip = any("АИП" in e.source for e in card.editions.get("airport", []))
    return int(aip), sum(1 for r in card.runways if r.length_m)


def _card(
    client: AeroTabClient, query: str
) -> tuple[AirportCard, list[AirportHit], list[AirportCard]]:
    """Return the chosen card, other name matches, and cards sharing its IATA code."""
    hits = find(client, query) if len(query.strip()) >= 2 else []
    if hits:
        top = hits[0]
        twins = {h.icao for h in hits[1:4] if top.iata and h.iata == top.iata}
        twins |= {v for k, v in top.codes.items() if k == "LOCAL" and ICAO4.fullmatch(v)}
        twins.discard(top.icao)
        cards = [client.airport(top.icao)]
        for code in sorted(twins):
            try:
                cards.append(client.airport(code))
            except AeroTabError:
                continue
        cards.sort(key=_aip_backed, reverse=True)
        exact = _rank(top, query.strip().upper())[0] < 3
        named = {c.icao for c in cards}
        others = [] if exact else [h for h in hits[1:5] if h.icao not in named]
        return cards[0], others, cards[1:]
    try:
        return client.airport(query), [], []
    except AeroTabError as exc:
        if exc.code in ("not_found", "invalid_argument", "invalid_upstream_data"):
            raise AeroTabError(
                "not_found",
                f"Аэродром «{query}» не найден. Уточните название или дайте код ИКАО (например UUEE).",
                404,
            ) from exc
        raise


def _runway(r) -> str:
    size = f" {r.length_m:.0f}×{r.width_m:.0f} м" if r.length_m and r.width_m else ""
    return f"{r.name}{size}"


def airport_info(client: AeroTabClient, query: str) -> Answer:
    card, others, twins = _card(client, query)
    day = today()
    sources: list[SourceNote] = [
        note(
            SECTIONS.get(section, section),
            edition.source,
            edition.cycle,
            edition.valid_from,
            edition.valid_to,
            day=day,
        )
        for section, editions in card.editions.items()
        if section in ("airport", "runways", "communications")
        for edition in editions[:1]
    ]
    codes = ", ".join(filter(None, [card.icao, card.iata]))
    archived = {
        section
        for section in ("runways", "communications")
        if any(e.source_id == ARCHIVE for e in card.editions.get(section, [])[:1])
    }
    runways = (
        ARCHIVE_ONLY
        if "runways" in archived
        else "; ".join(_runway(r) for r in card.runways) or "нет данных"
    )
    elevation = (
        f"; превышение {card.elevation_ft} фт ({card.elevation_ft * 0.3048:.0f} м)"
        if card.elevation_ft is not None
        else ""
    )
    spare = sum(1 for f in card.communications if f.reserve)
    reserve = f", из них резервных {spare}" if spare else ""
    frequencies = (
        f"частоты — {ARCHIVE_ONLY}"
        if "communications" in archived
        else f"частот: {len(card.communications)}{reserve}"
    )
    body = (
        f"ВПП и частоты — {ARCHIVE_ONLY}"
        if archived == {"runways", "communications"}
        else f"ВПП — {runways}; {frequencies}"
    )
    summary = f"{card.name} ({codes}): {body}{elevation}."
    warnings = []
    for twin in twins:
        label = twin.editions.get("airport", [None])[0]
        source = f", {label.source}" if label else ""
        warnings.append(
            f"У этого аэропорта есть вторая карточка с тем же кодом ИАТА {card.iata}: "
            f'{twin.name} ({twin.icao}{source}). Показана {card.icao}; другую — airport_info("{twin.icao}").'
        )
    if others:
        alternatives = ", ".join(f"{h.name} ({h.icao})" for h in others)
        warnings.append(f"По запросу нашлись и другие аэродромы: {alternatives}.")
    data = card.model_dump(
        mode="json", exclude={"editions", "source_url", "catalog_url", "source_label"}
    )
    if card.elevation_ft is not None:
        data["elevation_m"] = round(card.elevation_ft * 0.3048)
    if archived:
        data["archive_2014"] = {
            "note": "Архив AeroTab 2014 (BRED, AIRAC 1412) — не для навигации.",
            **{section: data.pop(section) for section in sorted(archived)},
        }
    return answer(
        summary,
        sources,
        day,
        warnings=warnings,
        links={"карточка": card.catalog_url, "данные": card.source_url},
        data=data,
    )


def find_airports(client: AeroTabClient, query: str, limit: int) -> Answer:
    hits = find(client, query, limit)
    day = today()
    sources = [note("список аэродромов", "Справочник AeroTab", None, None, None, day=day)]
    if not hits:
        return answer(
            f"По запросу «{query}» аэродромов не найдено. Попробуйте код ИКАО, ИАТА или другое написание.",
            sources,
            day,
        )
    listed = "; ".join(
        f"{h.icao}{'/' + h.iata if h.iata else ''} {h.name}" + (f", {h.place}" if h.place else "")
        for h in hits
    )
    rows = [
        {
            "icao": h.icao,
            "iata": h.iata or None,
            "name": h.name,
            "type": TYPES_RU.get(h.type or "", h.type),
            "place": h.place or None,
            "lat": h.lat,
            "lon": h.lon,
            "url": h.url,
        }
        for h in hits
    ]
    more = (
        "Возможно, найдено не всё: увеличьте limit или уточните запрос."
        if len(hits) == limit
        else None
    )
    return answer(f"Найдено {len(hits)}: {listed}.", sources, day, data=rows, more=more)


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a = (
        sin(radians(lat2 - lat1) / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    )
    return 12742.0 * asin(sqrt(a))


def airports_near(
    client: AeroTabClient,
    place: str | None,
    lat: float | None,
    lon: float | None,
    radius_km: float,
    include_small: bool,
    limit: int,
) -> Answer:
    if lat is None or lon is None:
        if not place:
            raise AeroTabError(
                "invalid_argument", "Укажите аэродром, город или координаты (lat, lon).", 400
            )
        card, _, _ = _card(client, place)
        lat, lon, centre = card.lat, card.lon, f"{card.name} ({card.icao})"
    else:
        centre = f"{lat:.4f}, {lon:.4f}"
    profile, release, day, rows = client.release_rows("ourairports")
    found = []
    for row in rows:
        p, geometry = row["properties"], row["geometry"]
        if p.get("kind") != "airport" or geometry.get("type") != "Point":
            continue
        if not include_small and p.get("type") not in ("large_airport", "medium_airport"):
            continue
        x, y = geometry["coordinates"][:2]
        distance = _km(lat, lon, y, x)
        if distance <= radius_km:
            found.append((distance, p, y, x))
    found.sort(key=lambda item: item[0])
    sources = [release_note("аэродромы рядом", profile.name, release, day)]
    if not found:
        hint = "" if include_small else " Добавьте мелкие аэродромы: include_small=true."
        return answer(
            f"В радиусе {radius_km:.0f} км от {centre} аэродромов не найдено.{hint}", sources, day
        )
    shown = found[:limit]
    listed = "; ".join(
        f"{p.get('icao') or p['ident']} {p.get('name')} — {d:.0f} км" for d, p, _, _ in shown
    )
    data = [
        {
            "ident": p.get("ident"),
            "icao": p.get("icao"),
            "iata": p.get("iata"),
            "name": p.get("name"),
            "type": TYPES_RU.get(p.get("type") or "", p.get("type")),
            "distance_km": round(d, 1),
            "lat": y,
            "lon": x,
        }
        for d, p, y, x in shown
    ]
    more = (
        f"Показано {len(shown)} из {len(found)}; увеличьте limit." if len(found) > limit else None
    )
    return answer(
        f"Рядом с {centre} в радиусе {radius_km:.0f} км: {listed}.",
        sources,
        day,
        data=data,
        more=more,
    )
