"""AeroTab MCP tools for public aviation data and AIRAC comparisons."""

from datetime import date
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .client import AeroTabClient
from .models import (
    AirportCard,
    AirportSearch,
    AirwayComparison,
    Catalog,
    FeatureKind,
    FeatureSearch,
    Language,
)

mcp = FastMCP(
    "AeroTab Data",
    instructions="Search and compare aeronautical reference data. "
    "Keep the source, edition and links in answers about changes.",
)
READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True
)
client = AeroTabClient()


@mcp.tool(annotations=READ_ONLY)
def list_sources() -> Catalog:
    """List AeroTab navigation data sources, coverage, access and AIRAC validity periods."""
    return client.catalog()


@mcp.tool(annotations=READ_ONLY)
def search_airports(
    query: Annotated[str, Field(min_length=2, max_length=80)],
    lang: Language = "en",
    limit: Annotated[int, Field(ge=1, le=20)] = 8,
) -> AirportSearch:
    """Find aerodromes by ICAO, IATA, local code or name in the combined AeroTab directory."""
    return client.search_airports(query, lang=lang, limit=limit)


@mcp.tool(annotations=READ_ONLY)
def get_airport(code: Annotated[str, Field(min_length=1, max_length=24)]) -> AirportCard:
    """Get an AeroTab aerodrome card with public runway and communication data."""
    return client.airport(code)


@mcp.tool(annotations=READ_ONLY)
def search_navigation_features(
    source: str,
    query: Annotated[str, Field(min_length=1, max_length=80)],
    cycle: Annotated[str | None, Field(pattern=r"^[0-9]{4}$")] = None,
    at: date | None = None,
    kind: FeatureKind | None = None,
    limit: Annotated[int, Field(ge=1, le=50)] = 20,
) -> FeatureSearch:
    """Search a public AeroTab release. Choose an AIRAC cycle or UTC date for AIP ENR 3."""
    return client.search_features(source, query, cycle=cycle, at=at, kind=kind, limit=limit)


@mcp.tool(annotations=READ_ONLY)
def compare_airway(
    airway: Annotated[str, Field(min_length=1, max_length=12)],
    from_cycle: Annotated[str, Field(pattern=r"^[0-9]{4}$")],
    to_cycle: Annotated[str, Field(pattern=r"^[0-9]{4}$")],
    limit: Annotated[int, Field(ge=1, le=100)] = 25,
) -> AirwayComparison:
    """Compare segment geometry and published limits for an AIP ENR 3 airway across AIRAC cycles."""
    return client.compare_airway(airway, from_cycle, to_cycle, limit=limit)


def main() -> None:
    try:
        mcp.run(transport="stdio")
    finally:
        client.close()
