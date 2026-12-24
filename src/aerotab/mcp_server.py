"""AeroTab MCP server: requests a pilot or controller would make, over stdio or HTTP."""

import argparse
import functools
import json
import logging
import os
from collections.abc import Callable
from time import monotonic
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field

from . import airports, navdata
from .answers import Answer, explain
from .client import AeroTabClient, AeroTabError
from .guide import TOPICS, guide_text

PUBLIC_URL = "https://aerotab.ru/mcp"
log = logging.getLogger("aerotab.mcp")
mcp = MCPServer(
    "aerotab",
    title="AeroTab",
    description="Аэродромы, полосы, частоты, трассы АИП России и циклы AIRAC.",
    instructions="Справочник аэронавигационных данных AeroTab. Начните с инструмента guide. "
    "Называйте источник и цикл AIRAC; предупреждение «⚠» передавайте первой фразой.",
    website_url="https://aerotab.ru/",
    version="0.2.0",
)
READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True
)
client = AeroTabClient()
Cycle = Annotated[
    str | None,
    Field(
        pattern=r"^[0-9]{4}$", description="Цикл AIRAC ГГНН, например 2613; пусто — действующий."
    ),
]


def tool(name: str, title: str, description: str) -> Callable:
    """Register a read-only tool that logs its outcome and explains AeroTab errors in Russian."""

    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def run(*args: Any, **kwargs: Any) -> Any:
            started, outcome = monotonic(), "ok"
            try:
                return fn(*args, **kwargs)
            except AeroTabError as exc:
                outcome = exc.code
                raise ToolError(explain(exc)) from exc
            finally:
                log.info(
                    json.dumps(
                        {
                            "tool": name,
                            "outcome": outcome,
                            "ms": round((monotonic() - started) * 1000),
                        }
                    )
                )

        return mcp.tool(name=name, title=title, description=description, annotations=READ_ONLY)(run)

    return register


@tool(
    "airport_info",
    "Показать сведения об аэродроме",
    "Сведения об одном аэродроме или аэропорте: взлётно-посадочные полосы (ВПП) с длиной и шириной, "
    "покрытие, огни, частоты связи (вышка, круг, подход, ATIS), координаты, превышение, коды ИКАО и ИАТА. "
    "English: airport, aerodrome, runways, frequencies, tower, approach, ATIS, elevation. "
    "Принимает код ИКАО (UUEE), ИАТА (SVO) или название по-русски или по-английски (Шереметьево, "
    "Pulkovo). Брать, когда спрашивают «какие полосы в …», «частоты …», «где находится аэропорт …». "
    "Список кандидатов по неточному названию — find_airports; соседние аэродромы — airports_near. "
    'Пример: airport_info(airport="Пулково"). Ответ: summary одной строкой, sources с источником и '
    "циклом AIRAC каждого раздела, data с полосами и частотами.",
)
def airport_info(
    airport: Annotated[
        str, Field(min_length=2, max_length=80, description="Код ИКАО/ИАТА или название аэродрома.")
    ],
) -> Answer:
    return airports.airport_info(client, airport)


@tool(
    "find_airports",
    "Найти аэродромы по названию или коду",
    "Поиск аэродромов, аэропортов, вертодромов по названию, городу или коду ИКАО/ИАТА/местному, "
    "по-русски или по-английски; возвращает список кандидатов с кодами и местом. "
    "English: find airport, search aerodrome, airport code lookup, which airport is. "
    "Брать, когда название неточное или нужно выбрать из нескольких («какой код у аэропорта Казани», "
    "«аэродромы с названием Бельбек»). Подробности одного аэродрома — airport_info. "
    'Пример: find_airports(query="Казань"). Ответ: summary со списком и data с кодами и координатами.',
)
def find_airports(
    query: Annotated[
        str, Field(min_length=2, max_length=80, description="Название, город или код.")
    ],
    limit: Annotated[int, Field(ge=1, le=20)] = 8,
) -> Answer:
    return airports.find_airports(client, query, limit)


@tool(
    "airports_near",
    "Найти аэродромы рядом с точкой",
    "Аэродромы в радиусе от аэродрома, города или координат, по расстоянию от ближнего; по умолчанию "
    "только аэропорты, мелкие площадки и вертодромы — include_small=true. Источник — OurAirports. "
    "English: airports nearby, nearest aerodrome, alternate airports, airfields around a point. "
    "Брать на «что рядом с …», «ближайшие аэродромы к …», «запасные около …». "
    'Пример: airports_near(place="Анадырь", radius_km=200). Ответ: summary со списком и data с '
    "расстоянием в км и координатами.",
)
def airports_near(
    place: Annotated[
        str | None, Field(max_length=80, description="Аэродром, город или код.")
    ] = None,
    lat: Annotated[float | None, Field(ge=-90, le=90)] = None,
    lon: Annotated[float | None, Field(ge=-180, le=180)] = None,
    radius_km: Annotated[float, Field(gt=0, le=1000)] = 100,
    include_small: bool = False,
    limit: Annotated[int, Field(ge=1, le=50)] = 15,
) -> Answer:
    return airports.airports_near(client, place, lat, lon, radius_km, include_small, limit)


@tool(
    "airway_info",
    "Показать трассу из АИП России",
    "Участки трассы ОВД из АИП России (ENR 3): точки по порядку, нижний и верхний эшелоны, "
    "длина участков, навигационная спецификация (RNAV, RNP), координаты концов. "
    "English: airway, ATS route, route segments, flight levels, AIP ENR 3. Обозначение можно писать "
    "латиницей или кириллицей (A333, А333). Цикл AIRAC — по умолчанию действующий. "
    "Брать на «покажи трассу …», «какие эшелоны на …». Изменения между циклами — airway_changes. "
    'Пример: airway_info(airway="A333"). Ответ: summary с маршрутом, data с участками.',
)
def airway_info(
    airway: Annotated[str, Field(min_length=1, max_length=12, description="Обозначение трассы.")],
    cycle: Cycle = None,
    limit: Annotated[int, Field(ge=1, le=200)] = 60,
) -> Answer:
    return navdata.airway_info(client, airway, cycle, limit)


@tool(
    "airway_changes",
    "Показать изменения трасс между циклами AIRAC",
    "Что изменилось в АИП России (ENR 3) между двумя циклами AIRAC: по одной трассе — добавленные, "
    "удалённые и изменённые участки со значениями до и после (эшелоны, длина, геометрия); без трассы — "
    "список всех изменившихся трасс. По умолчанию сравнивает действующий цикл с предыдущим. "
    "English: what changed, AIRAC changes, amendment, diff between cycles, airway update. "
    "Брать на «что изменилось на трассе А333 с прошлого цикла», «что нового в АИП». "
    'Пример: airway_changes(airway="А333"). Ответ: summary с числом изменений, data с подробностями.',
)
def airway_changes(
    airway: Annotated[str | None, Field(max_length=12, description="Трасса; пусто — все.")] = None,
    from_cycle: Cycle = None,
    to_cycle: Cycle = None,
    limit: Annotated[int, Field(ge=1, le=200)] = 50,
) -> Answer:
    return navdata.airway_changes(client, airway, from_cycle, to_cycle, limit)


@tool(
    "find_navdata",
    "Найти точку, трассу или зону ожидания",
    "Поиск в АИП России (ENR 3) по названию: точки маршрута (ППМ, РНС) с координатами и трассами, "
    "которые через них проходят; трассы по обозначению; зоны ожидания (holding) с курсом и "
    "направлением разворота. English: waypoint, fix, navaid, holding pattern, where is point. "
    "Брать на «где точка IVADA», «какие трассы через …», «зона ожидания …». Аэродромы — airport_info. "
    'Пример: find_navdata(query="IVADA"). Ответ: summary, data с airways, points, holdings.',
)
def find_navdata(
    query: Annotated[str, Field(min_length=2, max_length=80, description="Точка, трасса, РНС.")],
    cycle: Cycle = None,
    limit: Annotated[int, Field(ge=1, le=50)] = 20,
) -> Answer:
    return navdata.find_navdata(client, query, cycle, limit)


@tool(
    "airac_status",
    "Показать действующий цикл AIRAC и выпуски",
    "Какой цикл AIRAC действует сегодня, даты его начала и конца, когда следующий; какие источники "
    "есть в AeroTab (АИП России, OurAirports, Garmin), какие циклы опубликованы и открыты ли данные. "
    "English: current AIRAC cycle, effective date, next cycle, data sources, editions, coverage. "
    "Брать на «какой сейчас цикл», «когда новый AIRAC», «какие данные есть», «насколько свежие». "
    "Пример: airac_status(). Ответ: summary с датами, data по источникам.",
)
def airac_status() -> Answer:
    return navdata.airac_status(client)


@tool(
    "guide",
    "Справка AeroTab",
    "Справка о том, что умеет AeroTab и как читать ответы: темы начало, источники, airac, "
    "ограничения, примеры. English: help, how to use, what can you do, data sources, limitations. "
    "Брать, когда непонятно, какой инструмент нужен, или спрашивают о свежести и пределах данных. "
    'Пример: guide(topic="примеры"). Ответ: текст справки.',
)
def guide(
    topic: Annotated[str | None, Field(description="Тема: " + ", ".join(TOPICS) + ".")] = None,
) -> str:
    return guide_text(topic)


def http_app(path: str, hosts: list[str]):
    """Stateless Streamable HTTP app that accepts only the listed Host headers."""
    # Public read-only data with no cookies or keys: an Origin check protects nothing here and
    # rejects browser-originated connectors, so only the Host header is validated.
    security = TransportSecuritySettings(
        validate_origin=False, allowed_hosts=[h.strip() for h in hosts if h.strip()]
    )
    return mcp.streamable_http_app(
        streamable_http_path=path,
        stateless_http=True,
        json_response=True,
        transport_security=security,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="AeroTab MCP server")
    parser.add_argument(
        "--http", action="store_true", help="serve Streamable HTTP instead of stdio"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--path", default="/mcp")
    args = parser.parse_args()
    try:
        if not args.http:
            mcp.run(transport="stdio")
            return
        import uvicorn

        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
        hosts = os.environ.get("AEROTAB_MCP_ALLOWED_HOSTS", "aerotab.ru").split(",")
        app = http_app(args.path, [*hosts, f"127.0.0.1:{args.port}", f"localhost:{args.port}"])
        uvicorn.run(app, host=args.host, port=args.port, proxy_headers=True, log_level="warning")
    finally:
        client.close()


if __name__ == "__main__":
    main()
