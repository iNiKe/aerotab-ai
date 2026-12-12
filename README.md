# AeroTab AI

**Aeronautical data tools for developers and AI agents.** AeroTab AI connects a Python SDK, a versioned REST API, and an MCP server to the live [AeroTab aviation data platform](https://aerotab.ru/).

[Русская документация](README.ru.md) · [OpenAPI specification](openapi.json) · [Agent skill](skills/aerotab-data/SKILL.md)

## What you can query

| Task | Data and provenance |
| --- | --- |
| Find an aerodrome by code or name | The AeroTab directory returns an aerodrome ID, location, and catalog link |
| Read an aerodrome card | Runway dimensions, communications, and the catalog's reported AIRAC |
| Discover available navigation editions | AIP Russia (CAI), OurAirports and Garmin aera metadata, including AIRAC dates and access |
| Search a selected public release | AIP ENR 3 airways and holding fixes, or OurAirports aerodromes |
| Compare an AIP airway across editions | Added, removed and changed segments with old and new field values |

The versioned REST gateway and MCP server run in your environment. They read the public endpoints on aerotab.ru. Garmin's release metadata is public. Its map objects are available after sign-in to AeroTab Online.

## Quick start

Python 3.11+ and [uv](https://docs.astral.sh/uv/) are sufficient. Installing from GitHub needs no AeroTab API key for the public sources.

```bash
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0 aerotab catalog
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0 aerotab airport EGLL
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0 aerotab features "A333 IVADA" --source aip-enr3 --cycle 2612
```

### Python SDK

```bash
uv pip install "aerotab-data @ git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0"
```

```python
from aerotab import AeroTabClient

with AeroTabClient() as client:
    airport = client.airport("EGLL")
    print(airport.name, airport.catalog_url)

    changes = client.compare_airway("A333", "2612", "2613")
    for change in changes.results:
        print(change.segment, change.fields)
```

### REST and OpenAPI

```bash
uvx --from 'aerotab-data[api] @ git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0' aerotab-api
curl -fsS 'http://127.0.0.1:8765/v1/features?source=aip-enr3&q=A333+IVADA&cycle=2612'
```

The live API schema and interactive docs are at `http://127.0.0.1:8765/openapi.json` and `http://127.0.0.1:8765/docs`. The repository also includes the [OpenAPI contract](openapi.json) and [live upstream endpoints](docs/upstream.md) for integrations that call AeroTab directly.

### MCP and agent skill

Point an MCP host at the `aerotab-mcp` stdio server.

```json
{
  "mcpServers": {
    "aerotab": {
      "command": "uvx",
      "args": ["--from", "aerotab-data[mcp] @ git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0", "aerotab-mcp"]
    }
  }
}
```

For Codex, use the equivalent shell command:

```bash
codex mcp add aerotab -- uvx --from 'aerotab-data[mcp] @ git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0' aerotab-mcp
```

Install the [AeroTab Data skill](skills/aerotab-data/SKILL.md) in your host's skills directory to help an agent choose the correct source and edition. Try asking it to compare AIP airway A333 between AIRAC 2612 and 2613 and show what changed on the IVADA segment.

## Edition semantics

AIRAC intervals use UTC with an inclusive start and an exclusive end. Queries without a cycle use the release effective on the requested UTC date. OurAirports is a rolling snapshot with a snapshot date. The combined aerodrome directory has its own reported data provenance. For present-day flight decisions, cross-check the current official AIP and NOTAM.

## Development

```bash
uv sync --all-extras
uv run pytest
uv run ruff check .
```

The [MIT license](LICENSE) covers the toolkit code and documentation. Source data remains subject to each provider's terms. The repository contains no navigation archives, account credentials or Garmin payloads.
