"""Shared answer shape: a one-line summary first, then sources, validity, caveats and data."""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from .airac import cycle_id
from .client import AeroTabError
from .models import Release

NOTICE = (
    "Справочные данные AeroTab, не для принятия решений о текущем полёте: "
    "перед вылетом проверьте действующий АИП и NOTAM."
)
CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)
Validity = Literal["действует", "устарел", "ещё не вступил", "снимок", "без даты"]


class SourceNote(BaseModel):
    """Where one part of the answer comes from and whether it is in force today."""

    part: str = Field(description="Which part of the answer: аэродром, полосы, частоты, трасса…")
    source: str
    cycle: str | None = None
    valid_from: date | None = None
    valid_until: date | None = Field(None, description="Last day in force, inclusive (UTC).")
    status: Validity


class Answer(BaseModel):
    """Every tool answers with this shape; read `summary` first."""

    summary: str
    warnings: list[str] = Field(default_factory=list)
    sources: list[SourceNote] = Field(default_factory=list)
    notice: str = NOTICE
    links: dict[str, str] = Field(default_factory=dict)
    data: Any = None
    more: str | None = Field(None, description="How to get the part that was left out.")


def today() -> date:
    return datetime.now(UTC).date()


def note(
    part: str,
    source: str,
    cycle: str | None,
    start: date | None,
    end: date | None,
    *,
    day: date,
    snapshot: date | None = None,
) -> SourceNote:
    """Describe a source edition; `end` is the exclusive AIRAC end date."""
    if snapshot is not None:
        status: Validity = "снимок"
        start = snapshot
    elif start is None or end is None:
        status = "без даты"
    elif day < start:
        status = "ещё не вступил"
    elif day >= end:
        status = "устарел"
    else:
        status = "действует"
    until = end - timedelta(days=1) if end is not None else None
    return SourceNote(
        part=part, source=source, cycle=cycle, valid_from=start, valid_until=until, status=status
    )


def release_note(part: str, source_name: str, release: Release, day: date) -> SourceNote:
    return note(
        part,
        source_name,
        release.cycle,
        release.effective_from,
        release.effective_to,
        day=day,
        snapshot=release.snapshot if release.cycle is None else None,
    )


def plural(n: int, one: str, few: str, many: str) -> str:
    """Russian noun form for a count: 1 участок, 2 участка, 5 участков."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def ru_date(day: date) -> str:
    return day.strftime("%d.%m.%Y")


def _editions(items: list[SourceNote], until: bool) -> str:
    groups: dict[tuple[str, str | None], list[SourceNote]] = {}
    for item in items:
        groups.setdefault((item.source, item.cycle), []).append(item)
    parts = []
    for (source, cycle), notes in groups.items():
        day = notes[0].valid_until if until else notes[0].valid_from
        when = f", {'по' if until else 'с'} {ru_date(day)}" if day else ""
        what = ", ".join(n.part for n in notes)
        parts.append(f"{what} ({source}, цикл {cycle}{when})")
    return "; ".join(parts)


def stale_warnings(sources: list[SourceNote], day: date) -> list[str]:
    """One sentence for editions already out of force, one for editions not yet in force."""
    warnings = []
    old = [s for s in sources if s.status == "устарел"]
    new = [s for s in sources if s.status == "ещё не вступил"]
    if old:
        warnings.append(
            f"Устаревшие данные: {_editions(old, True)}. Сейчас действует цикл AIRAC {cycle_id(day)}."
        )
    if new:
        warnings.append(f"Данные будущего выпуска: {_editions(new, False)}.")
    archive = [s for s in sources if s.status == "без даты" and "Архив" in s.source]
    if archive:
        parts = ", ".join(f"{s.part} ({s.source})" for s in archive)
        warnings.append(
            f"Данные из архива без даты выпуска: {parts} — актуальность не подтверждена, "
            "сверьте с действующим АИП."
        )
    return warnings


def answer(
    summary: str,
    sources: list[SourceNote],
    day: date,
    *,
    context: list[SourceNote] | None = None,
    **fields: Any,
) -> Answer:
    """Build an answer whose first line names stale data before anything else.

    `context` lists editions the person chose on purpose, such as the older cycle of a
    comparison: they are cited but not reported as stale.
    """
    warnings = stale_warnings(sources, day) + list(fields.pop("warnings", []))
    if warnings:
        summary = "⚠ " + warnings[0] + "\n" + summary
    return Answer(
        summary=summary, warnings=warnings, sources=[*(context or []), *sources], **fields
    )


ERRORS = {
    "invalid_argument": "Запрос не понят: {message}",
    "not_found": "AeroTab такого не нашёл. Проверьте код ИКАО или название.",
    "rate_limited": "AeroTab просит подождать: слишком много запросов. Повторите через минуту.",
    "upstream_unavailable": "Сайт aerotab.ru сейчас не ответил. Повторите позже.",
    "invalid_upstream_data": "AeroTab вернул данные, которые нельзя проверить: {message}",
    "release_not_found": "Такого выпуска нет в AeroTab. Опубликованные циклы — инструмент airac_status.",
    "restricted_source": "Эти данные AeroTab открывает только после входа на сайте.",
    "ambiguous_airway": "У трассы в выпуске повторяется участок с разными данными, поэтому сравнение "
    "по участкам не выполнено. Покажите трассу в каждом цикле через airway_info или откройте "
    "журнал изменений https://aerotab.ru/updates/.",
}


def explain(exc: AeroTabError) -> str:
    """Turn a client error into a Russian sentence that says what to do next."""
    message = str(exc)
    if CYRILLIC.search(message):
        return message
    return ERRORS.get(exc.code, "Ошибка AeroTab: {message}").format(message=message)
