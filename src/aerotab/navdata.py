"""AIP ENR 3 answers: airways, points, holdings, changes between AIRAC cycles, cycle status."""

from collections import defaultdict
from difflib import get_close_matches
from itertools import product
from typing import Any

from .airac import cycle_id, cycle_period
from .answers import Answer, answer, release_note, ru_date, today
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
    for ident in _spellings(typed):
        if ident in idents:
            return ident, _segments(rows, ident)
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
    points = [segments[0]["from"], *(s.get("to") for s in segments)] if segments else []
    route = " – ".join(str(p) for p in points[:12]) + (" – …" if len(points) > 12 else "")
    summary = f"Трасса {ident}, АИП ENR 3, цикл {release.cycle}: {len(segments)} участков: {route}."
    more = (
        f"Показано {limit} из {len(segments)} участков; увеличьте limit."
        if len(segments) > limit
        else None
    )
    return answer(
        summary,
        [release_note(f"трасса {ident}", profile.name, release, day)],
        day,
        data=segments[:limit],
        more=more,
        links={"журнал изменений": client._site_link(profile.journal)},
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
    return from_cycle, to_cycle


def _signature(rows: list[dict[str, Any]]) -> dict[str, set[tuple]]:
    result: dict[str, set[tuple]] = defaultdict(set)
    for row in rows:
        p = row["properties"]
        if p.get("kind") == "airway":
            values = tuple(str(p.get(key)) for key in SEGMENT_FIELDS)
            result[p["ident"]].add(values + (str(row["geometry"].get("coordinates")),))
    return result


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
    links = {"журнал изменений": client._site_link(profile.journal)}
    if airway:
        ident, _ = _airway(after + before, airway)
        result = client.compare_airway(ident, from_cycle, to_cycle, limit=100)
        if not result.total:
            summary = f"Трасса {ident}: между циклами {from_cycle} и {to_cycle} изменений нет."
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
        return answer(summary, sources, day, context=context, data=data, more=more, links=links)
    old, new = _signature(before), _signature(after)
    changed = []
    for ident in sorted(old.keys() | new.keys()):
        a, b = old.get(ident, set()), new.get(ident, set())
        if a != b:
            status = "новая" if not a else "удалена" if not b else "изменена"
            changed.append({"airway": ident, "change": status, "segments_before": len(a),
                            "segments_after": len(b)})  # fmt: skip
    listed = ", ".join(f"{c['airway']} ({c['change']})" for c in changed[:limit])
    summary = (
        f"АИП ENR 3, циклы {from_cycle} → {to_cycle}: изменённых трасс — {len(changed)}"
        + (f": {listed}." if changed else ".")
        + " Подробности по трассе — airway_changes с указанием трассы."
    )
    more = f"Показано {limit} из {len(changed)}; увеличьте limit." if len(changed) > limit else None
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
                f"{p['point']} (трассы {', '.join(p['airways'][:6])})" for p in found_points[:5]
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
    return answer(summary, [release_note("АИП ENR 3", profile.name, release, day)], day, data=data)


def airac_status(client: AeroTabClient) -> Answer:
    day = today()
    start, end = cycle_period(day)
    current = cycle_id(day)
    catalog = client.catalog()
    rows, sources = [], []
    for source_id, profile in catalog.sources.items():
        releases = [r for r in catalog.releases if r.source == source_id]
        if not releases:
            continue
        latest = max(releases, key=lambda r: r.effective_from or r.snapshot or day)
        sources.append(release_note(source_id, profile.name, latest, day))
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
    warnings = (
        [f"В AeroTab нет действующего цикла {current} для: {', '.join(missing)}."]
        if missing
        else []
    )
    return answer(summary, sources, day, warnings=warnings, data=rows,
                  links={"каталог": catalog.catalog_url})  # fmt: skip
