"""AIP ENR 3 answers: airways, points, holdings, changes between AIRAC cycles, cycle status."""

from collections import defaultdict
from difflib import get_close_matches
from itertools import product
from typing import Any

from .airac import cycle_id, cycle_period
from .answers import Answer, answer, plural, release_note, ru_date, today
from .client import AeroTabClient, AeroTabError
from .models import Release

AIP = "aip-enr3"
# Russian letters a person may type for a Latin designator letter.
LOOKALIKE = {
    "А": "A", "В": "BVW", "Е": "E", "К": "K", "М": "M", "Н": "HN", "О": "O", "Р": "PR",
    "С": "C", "Т": "T", "Х": "X", "Б": "B", "Г": "G", "Л": "L", "У": "UY", "Ж": "J", "Д": "D",
    "З": "Z", "И": "I", "Ф": "F", "Ш": "W",
}  # fmt: skip
SEGMENT_FIELDS = ("from", "to", "lower", "upper", "distance_km", "nav_spec", "section")


def _spellings(text: str) -> list[str]:
    """Latin candidates for a designator typed with Russian letters, most likely first."""
    options = [LOOKALIKE.get(ch, ch) for ch in text.strip().upper()]
    return ["".join(chars) for chars in product(*options)][:16]


def _segments(rows: list[dict[str, Any]], ident: str) -> list[dict[str, Any]]:
    result = []
    for row in rows:
        p = row["properties"]
        if p.get("kind") == "airway" and p.get("ident") == ident:
            item = {key: p.get(key) for key in SEGMENT_FIELDS if p.get(key) is not None}
            coords = row["geometry"].get("coordinates") or []
            if len(coords) >= 2:
                item["from_lat"], item["from_lon"] = coords[0][1], coords[0][0]
                item["to_lat"], item["to_lon"] = coords[-1][1], coords[-1][0]
            result.append(item)
    return result


def _airway(rows: list[dict[str, Any]], typed: str) -> tuple[str, list[dict[str, Any]]]:
    idents = {r["properties"].get("ident") for r in rows if r["properties"].get("kind") == "airway"}
    matches = [ident for ident in _spellings(typed) if ident in idents]
    if len(matches) > 1:
        raise AeroTabError(
            "ambiguous_airway",
            f"«{typed}» можно прочитать как {' или '.join(matches)}: обе трассы есть в АИП ENR 3. "
            "Уточните обозначение латиницей.",
            409,
        )
    if matches:
        return matches[0], _segments(rows, matches[0])
    first = _spellings(typed)[0]
    named = sorted(i for i in idents if i)
    similar = [i for i in named if i.startswith(first)][:8] or get_close_matches(
        first, named, 8, 0.6
    )
    hint = f" Похожие: {', '.join(similar)}." if similar else ""
    raise AeroTabError("not_found", f"Трассы {first} нет в АИП ENR 3.{hint}", 404)


def airway_info(client: AeroTabClient, airway: str, cycle: str | None, limit: int) -> Answer:
    profile, release, day, rows = client.release_rows(AIP, cycle=cycle)
    ident, segments = _airway(rows, airway)
    points = [segments[0].get("from"), *(s.get("to") for s in segments)] if segments else []
    route = " – ".join(str(p) for p in points[:12]) + (" – …" if len(points) > 12 else "")
    summary = f"Трасса {ident}, АИП ENR 3, цикл {release.cycle}: {len(segments)} {plural(len(segments), 'участок', 'участка', 'участков')}: {route}."
    gaps = [
        s for s in segments if any(s.get(key) is None for key in ("lower", "upper", "distance_km"))
    ]
    cut = [str(p) for p in points if str(p).endswith("/")]
    warnings = []
    if gaps:
        names = ", ".join(f"{s.get('from')} – {s.get('to')}" for s in gaps[:5])
        warnings.append(
            f"В выпуске AeroTab у {len(gaps)} из {len(segments)} участков нет эшелона или длины "
            f"({names}): это пропуск в данных, а не «без ограничений» — сверьте с АИП ENR 3."
        )
    if cut:
        warnings.append(
            f"Имена точек обрезаны в выпуске AeroTab: {', '.join(cut[:5])} — полное имя в АИП ENR 3."
        )
    more = (
        f"Показано {limit} из {len(segments)} участков; увеличьте limit."
        if len(segments) > limit
        else None
    )
    return answer(
        summary,
        [release_note(f"трасса {ident}", profile.name, release, day)],
        day,
        warnings=warnings,
        data=segments[:limit],
        more=more,
        links={"журнал изменений": _journal(client, profile.journal, release.cycle, ident)},
    )


def _aip_releases(client: AeroTabClient) -> list[Release]:
    releases = [r for r in client.catalog().releases if r.source == AIP and r.effective_from]
    return sorted(releases, key=lambda r: r.effective_from)


def _pair(client: AeroTabClient, from_cycle: str | None, to_cycle: str | None):
    releases = _aip_releases(client)
    cycles = [r.cycle for r in releases]
    day = today()
    if to_cycle is None:
        active = [r for r in releases if r.effective_from <= day < r.effective_to]
        to_cycle = (active or releases)[-1].cycle
    if to_cycle not in cycles:
        raise AeroTabError(
            "release_not_found", f"Цикла {to_cycle} нет. Есть: {', '.join(cycles)}.", 404
        )
    if from_cycle is None:
        index = cycles.index(to_cycle)
        if index == 0:
            raise AeroTabError(
                "release_not_found", f"Цикл {to_cycle} — самый ранний в AeroTab.", 404
            )
        from_cycle = cycles[index - 1]
    if from_cycle not in cycles:
        raise AeroTabError(
            "release_not_found", f"Цикла {from_cycle} нет. Есть: {', '.join(cycles)}.", 404
        )
    if cycles.index(from_cycle) >= cycles.index(to_cycle):
        raise AeroTabError(
            "invalid_argument",
            f"Сравнение идёт от раннего цикла к позднему: {from_cycle} должен быть раньше {to_cycle}.",
            400,
        )
    return from_cycle, to_cycle


SCOPE = (
    "Сравнены эшелоны, длины, навигационная спецификация и геометрия; изменения органов ОВД, "
    "частот, путевых углов и примечаний этот инструмент не видит — они в журнале изменений по ссылке."
)
KINDS = {"airway": "трасса", "holding": "схема ожидания"}


def _signature(rows: list[dict[str, Any]]) -> dict[tuple[str, str], set[tuple]]:
    result: dict[tuple[str, str], set[tuple]] = defaultdict(set)
    for row in rows:
        p = row["properties"]
        if p.get("kind") in KINDS:
            values = tuple(sorted((k, str(v)) for k, v in p.items() if k not in ("kind", "ident")))
            result[(p["kind"], p["ident"])].add(values + (str(row["geometry"].get("coordinates")),))
    return result


def _journal(client: AeroTabClient, journal: str, cycle: str, query: str | None) -> str:
    params = f"?cycle={cycle}" + (f"&q={query}" if query else "")
    return client._site_link(journal.rstrip("/") + "/" + params + "#airac-results")


def airway_changes(
    client: AeroTabClient,
    airway: str | None,
    from_cycle: str | None,
    to_cycle: str | None,
    limit: int,
) -> Answer:
    from_cycle, to_cycle = _pair(client, from_cycle, to_cycle)
    profile, left, day, before = client.release_rows(AIP, cycle=from_cycle)
    _, right, _, after = client.release_rows(AIP, cycle=to_cycle)
    context = [release_note("исходный цикл", profile.name, left, day)]
    sources = [release_note("новый цикл", profile.name, right, day)]
    if airway:
        ident, _ = _airway(after + before, airway)
        links = {"журнал изменений": _journal(client, profile.journal, to_cycle, ident)}
        result = client.compare_airway(ident, from_cycle, to_cycle, limit=100)
        if not result.total:
            summary = (
                f"Трасса {ident}, циклы {from_cycle} → {to_cycle}: изменений эшелонов, длин и "
                "геометрии нет."
            )
        else:
            kinds = defaultdict(int)
            for change in result.results:
                kinds[change.change] += 1
            parts = {"added": "добавлено", "removed": "удалено", "modified": "изменено"}
            counts = ", ".join(f"{parts[k]} {v}" for k, v in kinds.items())
            breakdown = f" ({counts})" if len(result.results) == result.total else ""
            summary = (
                f"Трасса {ident}, циклы {from_cycle} → {to_cycle}: изменённых участков — "
                f"{result.total}{breakdown}."
            )
        more = (
            f"Показано {limit} из {result.total}; увеличьте limit."
            if result.total > limit
            else None
        )
        data = [c.model_dump(mode="json") for c in result.results[:limit]]
        return answer(
            summary + " " + SCOPE, sources, day, context=context, data=data, more=more, links=links
        )
    old, new = _signature(before), _signature(after)
    changed = []
    for kind, ident in sorted(old.keys() | new.keys()):
        a, b = old.get((kind, ident), set()), new.get((kind, ident), set())
        if a != b:
            status = "добавлена" if not a else "удалена" if not b else "изменена"
            changed.append({"object": ident, "kind": KINDS[kind], "change": status,
                            "records_before": len(a), "records_after": len(b)})  # fmt: skip
    airways = [c for c in changed if c["kind"] == "трасса"]
    listed = ", ".join(f"{c['object']} ({c['change']})" for c in changed[:limit])
    summary = (
        f"АИП ENR 3, циклы {from_cycle} → {to_cycle}: изменённых трасс — {len(airways)}, "
        f"схем ожидания — {len(changed) - len(airways)}"
        + (f": {listed}." if changed else ".")
        + " "
        + SCOPE
    )
    more = f"Показано {limit} из {len(changed)}; увеличьте limit." if len(changed) > limit else None
    links = {"журнал изменений": _journal(client, profile.journal, to_cycle, None)}
    return answer(
        summary, sources, day, context=context, data=changed[:limit], more=more, links=links
    )


def find_navdata(client: AeroTabClient, query: str, cycle: str | None, limit: int) -> Answer:
    profile, release, day, rows = client.release_rows(AIP, cycle=cycle)
    words = [w.casefold() for w in query.split()]
    candidates = {c.casefold() for c in _spellings(query)}
    airways, points, holdings = set(), {}, []
    for row in rows:
        p = row["properties"]
        if p.get("kind") == "airway":
            if str(p.get("ident", "")).casefold() in candidates:
                airways.add(p["ident"])
            coords = row["geometry"].get("coordinates") or []
            for key, coord in (("from", coords[:1]), ("to", coords[-1:])):
                name = str(p.get(key) or "")
                if name and (
                    name.casefold() in candidates or all(w in name.casefold() for w in words)
                ):
                    item = points.setdefault(name, {"point": name, "airways": set()})
                    item["airways"].add(p["ident"])
                    if coord:
                        item["lat"], item["lon"] = coord[0][1], coord[0][0]
        elif p.get("kind") == "holding" and all(
            w in str(p.get("ident", "")).casefold() for w in words
        ):
            x, y = row["geometry"]["coordinates"][:2]
            holdings.append({**p, "lat": y, "lon": x})
    found_points = [{**v, "airways": sorted(v["airways"])} for v in points.values()][:limit]
    parts = []
    if airways:
        parts.append("трассы " + ", ".join(sorted(airways)))
    if found_points:
        parts.append(
            "точки "
            + "; ".join(
                f"{p['point']} (трассы {', '.join(p['airways'])})" for p in found_points[:5]
            )
            + (
                f" и ещё {len(points) - 5} {plural(len(points) - 5, 'точка', 'точки', 'точек')} — в data"
                if len(points) > 5
                else ""
            )
        )
    if holdings:
        parts.append(f"зоны ожидания: {len(holdings)}")
    summary = (
        f"АИП ENR 3, цикл {release.cycle}, «{query}»: " + "; ".join(parts) + "."
        if parts
        else f"В АИП ENR 3 (цикл {release.cycle}) по «{query}» ничего не найдено. "
        "АИП ENR 3 содержит трассы и зоны ожидания; аэродромы ищите через find_airports."
    )
    data = {"airways": sorted(airways), "points": found_points, "holdings": holdings[:limit]}
    more = (
        f"Показано не всё (точек {len(points)}, зон ожидания {len(holdings)}); "
        "уточните запрос или увеличьте limit."
        if len(points) > limit or len(holdings) > limit
        else None
    )
    return answer(
        summary, [release_note("АИП ENR 3", profile.name, release, day)], day, data=data, more=more
    )


def _card_lag(client: AeroTabClient, current: str) -> str | None:
    """Aerodrome cards are built separately from the releases: report when they lag behind."""
    try:
        card = client.airport("UUEE")
    except AeroTabError:
        return "Не удалось проверить, по какому циклу сейчас карточки аэродромов."
    cycles = sorted({e.cycle for items in card.editions.values() for e in items if e.cycle})
    if cycles and current not in cycles:
        return (
            f"Карточки аэродромов (полосы, частоты) пока по циклу {', '.join(cycles)}, "
            f"а не по действующему {current}; цикл каждой карточки — в ответе airport_info."
        )
    return None


def airac_status(client: AeroTabClient) -> Answer:
    day = today()
    start, end = cycle_period(day)
    current = cycle_id(day)
    catalog = client.catalog()
    rows, sources, published = [], [], []
    for source_id, profile in catalog.sources.items():
        releases = [r for r in catalog.releases if r.source == source_id]
        if not releases:
            continue
        latest = max(releases, key=lambda r: r.effective_from or r.snapshot or day)
        active = [r for r in releases if r.effective_from and r.effective_to
                  and r.effective_from <= day < r.effective_to]  # fmt: skip
        sources.append(release_note(source_id, profile.name, (active or [latest])[0], day))
        if active and latest.effective_from and latest.effective_from > day:
            published.append(
                f"{profile.name} — цикл {latest.cycle}, с {ru_date(latest.effective_from)}"
            )
        rows.append({
            "source": source_id, "name": profile.name, "coverage": profile.coverage,
            "access": "открыто" if profile.access == "public" else "после входа на сайте",
            "cycles": [r.cycle for r in releases if r.cycle] or None,
            "snapshot": latest.snapshot.isoformat() if latest.snapshot else None,
            "has_current_cycle": any(r.cycle == current for r in releases) if latest.cycle else None,
        })  # fmt: skip
    missing = [r["name"] for r in rows if r["has_current_cycle"] is False]
    summary = (
        f"Сейчас действует цикл AIRAC {current}: с {ru_date(start)} по "
        f"{ru_date(end.fromordinal(end.toordinal() - 1))}, следующий — с {ru_date(end)}."
    )
    if published:
        summary += f" Следующий цикл уже опубликован: {'; '.join(published)}."
    warnings = (
        [f"В AeroTab нет действующего цикла {current} для: {', '.join(missing)}."]
        if missing
        else []
    )
    lagging = _card_lag(client, current)
    if lagging:
        warnings.append(lagging)
    return answer(summary, sources, day, warnings=warnings, data=rows,
                  links={"каталог": catalog.catalog_url})  # fmt: skip
