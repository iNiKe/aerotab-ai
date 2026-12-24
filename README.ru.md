# AeroTab AI

**Аэронавигационные данные для разработчиков и ИИ-агентов.** Проект объединяет Python SDK, версионируемый REST API и MCP-сервер поверх [авиационной платформы AeroTab](https://aerotab.ru/).

[English documentation](README.md) · [OpenAPI](openapi.json) · [Skill для ИИ-агентов](skills/aerotab-data/SKILL.md)

| Задача | Что вернёт инструмент |
| --- | --- |
| Найти аэродром по коду или названию | Идентификатор, координаты и ссылку на карточку в каталоге |
| Получить данные аэродрома | ВПП, частоты связи и заявленный цикл AIRAC для карточки |
| Выбрать источник и выпуск | Покрытие, даты и режим доступа к АИП России, OurAirports и Garmin aera |
| Найти объект в конкретном выпуске | Оцифрованные трассы ОВД и точки ожидания АИП ENR 3 или аэродромы OurAirports |
| Сравнить трассу между двумя AIRAC | Добавленные, удалённые и изменённые участки со значениями до и после |

REST-шлюз и MCP-сервер запускаются в вашем окружении и читают данные с aerotab.ru. Для Garmin доступны метаданные выпусков. Объекты Garmin открываются в AeroTab Online после входа.

## Быстрый старт

Установите Python 3.11+ и [uv](https://docs.astral.sh/uv/). Для публичных источников ключ AeroTab не требуется.

```bash
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.2.0 aerotab catalog
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.2.0 aerotab airport UUEE
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.2.0 aerotab compare-airway A333 2612 2613
```

### Python SDK

```bash
uv pip install "aerotab-data @ git+https://github.com/iNiKe/aerotab-ai.git@v0.2.0"
```

```python
from aerotab import AeroTabClient

with AeroTabClient() as client:
    airport = client.airport("UUEE")
    print(airport.name, airport.catalog_url)

    result = client.search_features("aip-enr3", "A333 IVADA", cycle="2612")
    print(result.release, result.data_url, result.results)
```

### REST API

```bash
uvx --from 'aerotab-data[api] @ git+https://github.com/iNiKe/aerotab-ai.git@v0.2.0' aerotab-api
curl -fsS 'http://127.0.0.1:8765/v1/airways/A333/changes?from_cycle=2612&to_cycle=2613'
```

Интерактивная документация открывается на `http://127.0.0.1:8765/docs`. В репозитории есть [контракт OpenAPI](openapi.json) и [описание исходных HTTP-эндпоинтов AeroTab](docs/upstream.md).

### MCP и skill

MCP-сервер отвечает на вопросы пилота и диспетчера по-русски и по-английски; инструменты названы по просьбам:

| Инструмент | О чём спросить |
| --- | --- |
| `airport_info` | полосы, частоты, координаты и превышение аэродрома по коду ИКАО, ИАТА или названию |
| `find_airports` | кандидаты по неточному названию или коду |
| `airports_near` | аэродромы рядом с местом или координатами, от ближнего |
| `airway_info` | участки и эшелоны трассы из АИП России, ENR 3 |
| `airway_changes` | что изменилось между циклами AIRAC: по трассе или по всем |
| `find_navdata` | точка, трасса или зона ожидания ENR 3 по названию |
| `airac_status` | действующий цикл AIRAC и опубликованные выпуски |
| `guide` | справка: источники, AIRAC, ограничения, примеры |

Каждый ответ начинается строкой `summary`; устаревшие данные названы в первой строке, у каждой части ответа указаны источник и срок действия цикла AIRAC, а также предупреждение, что данные не для решений о текущем полёте. Все инструменты только читают.

Клиент MCP запускает `aerotab-mcp` через stdio; по сети — `aerotab-mcp --http --port 8790` (Streamable HTTP, ревизии протокола 2025-11-25 и 2026-07-28; за прокси укажите имя хоста в `AEROTAB_MCP_ALLOWED_HOSTS`). Команда для Codex:

```bash
codex mcp add aerotab -- uvx --from 'aerotab-data[mcp] @ git+https://github.com/iNiKe/aerotab-ai.git@v0.2.0' aerotab-mcp
```

[Skill AeroTab Data](skills/aerotab-data/SKILL.md) помогает агенту выбрать источник и цикл, сохранить ссылки и корректно объяснить изменения. Пример запроса: «Сравни трассу A333 в AIRAC 2612 и 2613. Покажи, какая нижняя граница была и стала на участке через IVADA».

Даты AIRAC интерпретируются в UTC. Начало периода включительно, конец исключительно. Для OurAirports указывается дата снимка. Для решений о текущем полёте сверяйтесь с действующими официальными АИП и NOTAM.

[Лицензия MIT](LICENSE) распространяется на код и документацию проекта. Для исходных данных действуют условия их поставщиков.
