"""Stable response types shared by the SDK, HTTP API and MCP server."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

FeatureKind = Literal["airport", "airway", "holding", "navaid", "waypoint"]
Language = Literal["en", "ru"]
ReleaseStatus = Literal["active", "archived", "upcoming", "snapshot"]


class Source(BaseModel):
    name: str
    versioning: Literal["airac", "snapshot"]
    access: Literal["public", "session"]
    coverage: str
    journal: str
    capabilities: list[FeatureKind]


class Release(BaseModel):
    source: str
    cycle: str | None
    file: str
    count: int
    effective_from: date | None = None
    effective_to: date | None = None
    snapshot: date | None = None
    revision: str | None = None
    regions: list[str] = Field(default_factory=list)


class Catalog(BaseModel):
    schema_version: Literal[2] = Field(alias="schema")
    sources: dict[str, Source]
    releases: list[Release]
    catalog_url: str


class AirportHit(BaseModel):
    icao: str
    iata: str | None = None
    name: str
    type: str | None = None
    lat: float | None = None
    lon: float | None = None
    country: str | None = None
    place: str | None = None
    url: str
    codes: dict[str, str] = Field(default_factory=dict)


class AirportSearch(BaseModel):
    query: str
    results: list[AirportHit]
    source_url: str


class Runway(BaseModel):
    name: str
    length_m: float | None = None
    width_m: float | None = None
    bearing_deg: float | None = None
    surface: str | None = None
    lighted: bool | None = None


class Frequency(BaseModel):
    callsign: str | None = None
    kind: str | None = None
    frequency_mhz: float
    reserve: bool | None = Field(
        None, description="Reserve (secondary) frequency, often shared by every ATS unit."
    )
    remark: str | None = Field(None, description="Source remark: sector, runways, hours, O/R.")


class SectionEdition(BaseModel):
    source: str
    source_id: str | None = None
    cycle: str | None = None
    status: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None


class AirportCard(BaseModel):
    icao: str
    iata: str | None = None
    name: str
    lat: float
    lon: float
    elevation_ft: int | None = None
    source_label: str
    reported_airac: str | None = None
    source_url: str
    catalog_url: str
    runways: list[Runway]
    communications: list[Frequency]
    editions: dict[str, list[SectionEdition]] = Field(default_factory=dict)


class Feature(BaseModel):
    type: Literal["Feature"]
    geometry: dict[str, Any]
    properties: dict[str, Any]


class FeatureSearch(BaseModel):
    query: str
    source: str
    release: Release
    evaluated_on_utc: date
    release_status: ReleaseStatus
    data_url: str
    map_url: str
    journal_url: str
    total: int
    results: list[Feature]


class ValueChange(BaseModel):
    before: Any
    after: Any


class AirwaySegment(BaseModel):
    from_fix: str
    to_fix: str
    section: str | None = None


class AirwayChange(BaseModel):
    segment: AirwaySegment
    change: Literal["added", "removed", "modified"]
    fields: dict[str, ValueChange]


class AirwayComparison(BaseModel):
    airway: str
    source: Literal["aip-enr3"] = "aip-enr3"
    from_release: Release
    to_release: Release
    from_data_url: str
    to_data_url: str
    total: int
    results: list[AirwayChange]
