# AeroTab HTTP data sources

These HTTPS endpoints are served by [aerotab.ru](https://aerotab.ru/). The SDK uses JSON and honors the public/session flag in the catalog.

| Interface | Live example | Result |
| --- | --- | --- |
| Source catalog | [Navigation manifest](https://aerotab.ru/online/navdata.php?file=manifest.json) | Schema 2, source capabilities and release entries |
| Search the AeroTab directory | [Search EGLL](https://aerotab.ru/airport/search?q=EGLL&lang=en&limit=5) | Aerodrome identifiers and catalog links |
| Aerodrome card | [EGLL](https://aerotab.ru/airport/map-card?airport=EGLL) | Published airport, runway and communications information |
| AIP changes | [AIP journal](https://aerotab.ru/updates/) | Human-readable comparisons |
| Garmin changes | [Garmin journal](https://aerotab.ru/garmin/updates/) | Human-readable comparisons |
| OurAirports changes | [OurAirports journal](https://aerotab.ru/online/ourairports-updates.php) | Human-readable comparisons |

For a public navigation release, pass its manifest `file` value to `/online/navdata.php?file=`. The response is a GeoJSON FeatureCollection extended with `source` and `cycle`. A client should confirm both values and preserve the selected release dates. Use the paired journal to read source-specific change notes.

The [OpenAPI contract](../openapi.json) describes the local `aerotab-api` gateway. It selects releases, normalizes aerodrome results and exposes bounded queries over the upstream data.
