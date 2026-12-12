"""Read-only, self-hostable REST gateway backed by the AeroTab SDK."""

from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .client import AeroTabClient, AeroTabError
from .models import (
    AirportCard,
    AirportSearch,
    AirwayComparison,
    Catalog,
    FeatureKind,
    FeatureSearch,
    Language,
)


class ErrorDetails(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetails


@asynccontextmanager
async def lifespan(app: FastAPI):
    with AeroTabClient() as client:
        app.state.aerotab = client
        yield


app = FastAPI(
    title="AeroTab Data API",
    version="0.1.0",
    description="Read published aeronautical data with source and edition provenance. "
    "This self-hosted gateway queries the live AeroTab public data service.",
    servers=[{"url": "http://127.0.0.1:8765", "description": "Local AeroTab API gateway"}],
    lifespan=lifespan,
    responses={
        code: {"description": description, "model": ErrorResponse}
        for code, description in {
            400: "Invalid filters or edition selection",
            403: "Source objects require an AeroTab Online session",
            404: "Matching resource or release not found",
            409: "Ambiguous source records",
            429: "Upstream AeroTab rate limit",
            502: "Upstream response unavailable or invalid",
        }.items()
    },
)


def sdk(request: Request) -> AeroTabClient:
    return request.app.state.aerotab


Session = Annotated[AeroTabClient, Depends(sdk)]
Cycle = Annotated[str, Query(pattern=r"^[0-9]{4}$", description="Four-digit AIRAC cycle")]


@app.exception_handler(AeroTabError)
async def aero_error(request: Request, error: AeroTabError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status, content={"error": {"code": error.code, "message": str(error)}}
    )


@app.get("/v1/catalog", operation_id="listSources")
def catalog(client: Session) -> Catalog:
    """List sources, their coverage, access and release dates."""
    return client.catalog()


@app.get("/v1/airports", operation_id="searchAirports")
def airports(
    client: Session,
    q: Annotated[str, Query(min_length=2, max_length=80, description="Aerodrome code or name")],
    lang: Language = "en",
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> AirportSearch:
    """Search the combined AeroTab aerodrome directory."""
    return client.search_airports(q, lang=lang, limit=limit)


@app.get("/v1/airports/{code}", operation_id="getAirport")
def airport(
    client: Session,
    code: Annotated[str, Path(min_length=1, max_length=24, description="ICAO or local identifier")],
) -> AirportCard:
    """Read a published AeroTab aerodrome card with runways and communications."""
    return client.airport(code)


@app.get("/v1/features", operation_id="searchNavigationFeatures")
def features(
    client: Session,
    source: Annotated[str, Query(min_length=1, max_length=32)],
    q: Annotated[str, Query(min_length=1, max_length=80, description="Identifier or match terms")],
    cycle: Annotated[str | None, Query(pattern=r"^[0-9]{4}$")] = None,
    at: Annotated[date | None, Query(description="UTC date for effective AIRAC selection")] = None,
    kind: FeatureKind | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> FeatureSearch:
    """Search one public edition by cycle, UTC date or currently effective release."""
    return client.search_features(source, q, cycle=cycle, at=at, kind=kind, limit=limit)


@app.get("/v1/airways/{airway}/changes", operation_id="compareAirway")
def compare(
    client: Session,
    airway: Annotated[str, Path(min_length=1, max_length=12)],
    from_cycle: Cycle,
    to_cycle: Cycle,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AirwayComparison:
    """Compare AIP ENR 3 airway segment attributes between two AIRAC cycles."""
    return client.compare_airway(airway, from_cycle, to_cycle, limit=limit)


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765)
