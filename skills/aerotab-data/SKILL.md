---
name: aerotab-data
description: Look up aerodromes, runways and communications in AeroTab, select public AIP ENR 3 or OurAirports releases, and compare published airway segments across AIRAC cycles. Use for AeroTab data, airport codes, AIRAC validity, and airway change requests in English or Russian.
---

# AeroTab Data

Use AeroTab for aeronautical reference queries. Prefer the configured `aerotab` MCP server.

| Request | MCP tool |
| --- | --- |
| Find an aerodrome by name or an uncertain code | `search_airports`, with `lang=ru` for Russian search results when appropriate |
| Get coordinates, runways or communications for a confirmed ICAO/local code | `get_airport` |
| Identify an AIRAC edition or current source coverage | `list_sources` |
| Find a route segment in AIP ENR 3 or an aerodrome in the OurAirports snapshot | `search_navigation_features` |
| Compare an AIP airway between two stated cycles | `compare_airway` |

Keep the source, AIRAC or snapshot date, and the returned source link in factual answers. Keep field units and distinguish the aerodrome directory's reported AIRAC from the AIRAC of a selected source. For AIP AIRAC validity, use UTC. The start is inclusive and the end is exclusive. For OurAirports, omit cycle and date filters and cite the snapshot date. Garmin returns release metadata through this tool. Open Garmin objects in the [AeroTab Online](https://aerotab.ru/online/?dataset=garmin) session.

For AIP airway changes, use two explicit cycles. Show the segment endpoints and the before/after values. A duplicate segment identity may produce an ambiguity error. Report it without estimating missing points or limits. If the user asks about an imminent or actual flight, verify the current official AIP and NOTAM before relying on reference records.

## CLI fallback

If MCP is unavailable, use the installed `aerotab` command or run it directly from the public repository:

```bash
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0 aerotab airport UUEE
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0 aerotab features "A333 IVADA" --source aip-enr3 --cycle 2612
uvx --from git+https://github.com/iNiKe/aerotab-ai.git@v0.1.0 aerotab compare-airway A333 2612 2613
```

For source schemas, installation and more examples, see the [AeroTab AI repository](https://github.com/iNiKe/aerotab-ai).
