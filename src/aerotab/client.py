"""HTTP client for AeroTab's public data surfaces."""

import re
from collections import OrderedDict
from datetime import UTC, date, datetime
from json import JSONDecodeError, loads
from threading import RLock
from time import monotonic
from typing import Any, Self
from urllib.parse import urlencode, urljoin, urlsplit

import httpx
from pydantic import ValidationError

from .models import (
    AirportCard,
    AirportHit,
    AirportSearch,
    AirwayChange,
    AirwayComparison,
    AirwaySegment,
    Catalog,
    Feature,
    FeatureKind,
    FeatureSearch,
    Frequency,
    Language,
    Release,
    ReleaseStatus,
    Runway,
    SectionEdition,
    Source,
    ValueChange,
)

DEFAULT_ORIGIN = "https://aerotab.ru"
MANIFEST = "/online/navdata.php"
CYCLE = re.compile(r"\d{4}", re.ASCII)
ICAO = re.compile(r"[A-Z0-9][A-Z0-9-]{0,23}", re.ASCII)
DATASET = re.compile(r"[a-z][a-z0-9-]{1,32}-[a-f0-9]{24}\.json", re.ASCII)
MAX_RESPONSE_BYTES = 48 * 1024 * 1024
CATALOG_TTL = 120


class AeroTabError(Exception):
    """A structured input, availability or upstream data error."""

    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _input(message: str) -> AeroTabError:
    return AeroTabError("invalid_argument", message, 400)


def _response(message: str) -> AeroTabError:
    return AeroTabError("invalid_upstream_data", message, 502)


def _query(value: str, minimum: int, maximum: int = 80) -> str:
    text = value.strip()
    if not minimum <= len(text) <= maximum:
        raise _input(f"Query must contain {minimum} to {maximum} characters.")
    return text


def _limit(value: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise _input(f"Limit must be an integer between 1 and {maximum}.")
    return value


def _utc_today() -> date:
    return datetime.now(UTC).date()


def _status(release: Release, day: date) -> ReleaseStatus:
    if release.cycle is None:
        if release.snapshot is None:
            raise _response("Snapshot date is missing from the catalog.")
        return "snapshot"
    if (
        release.effective_from is None
        or release.effective_to is None
        or release.effective_from >= release.effective_to
    ):
        raise _response("AIRAC validity interval is missing or invalid.")
    if day < release.effective_from:
        return "upcoming"
    if day >= release.effective_to:
        return "archived"
    return "active"


class AeroTabClient:
    """Read public AeroTab data with bounded requests and in-process snapshot caching."""

    def __init__(
        self,
        origin: str = DEFAULT_ORIGIN,
        *,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        url = httpx.URL(origin)
        if (
            url.scheme != "https"
            or not url.host
            or url.path not in ("", "/")
            or url.query
            or url.fragment
            or url.username
            or url.password
        ):
            raise ValueError("origin must be an HTTPS origin without credentials or a path")
        self._origin = str(url).rstrip("/")
        self._http = httpx.Client(
            base_url=self._origin,
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            headers={
                "Accept": "application/json, application/geo+json",
                "User-Agent": "AeroTab-Data/0.1",
            },
        )
        self._lock = RLock()
        self._catalog: tuple[float, Catalog] | None = None
        self._snapshots: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _url(self, path: str, params: dict[str, str | int] | None = None) -> str:
        return self._origin + path + ("?" + urlencode(params) if params else "")

    def _site_link(self, link: str) -> str:
        url = urljoin(self._origin + "/online/", link)
        if urlsplit(url).netloc != urlsplit(self._origin).netloc or urlsplit(url).scheme != "https":
            raise _response("Unexpected external link returned by AeroTab.")
        return url

    def _json(self, path: str, params: dict[str, str | int]) -> dict[str, Any]:
        try:
            with self._http.stream("GET", path, params=params) as response:
                if response.status_code == 404:
                    raise AeroTabError("not_found", "AeroTab did not find this resource.", 404)
                if response.status_code == 429:
                    raise AeroTabError("rate_limited", "AeroTab rate limited this request.", 429)
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0]
                if content_type not in ("application/json", "application/geo+json"):
                    raise _response("AeroTab did not return JSON.")
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise _response("AeroTab response exceeded the configured size limit.")
                    body.extend(chunk)
            data = loads(body)
        except httpx.HTTPError as exc:
            raise AeroTabError("upstream_unavailable", "AeroTab HTTP request failed.", 502) from exc
        except (JSONDecodeError, UnicodeDecodeError) as exc:
            raise _response("AeroTab returned malformed JSON.") from exc
        if not isinstance(data, dict):
            raise _response("AeroTab did not return a JSON object.")
        return data

    def catalog(self) -> Catalog:
        """Return source access, capabilities, snapshots and AIRAC validity periods."""
        with self._lock:
            if self._catalog is None or self._catalog[0] <= monotonic():
                params = {"file": "manifest.json"}
                data = self._json(MANIFEST, params)
                try:
                    catalog = Catalog.model_validate(
                        {**data, "catalog_url": self._url(MANIFEST, params)}
                    )
                    seen: set[tuple[str, str | None]] = set()
                    for release in catalog.releases:
                        key = (release.source, release.cycle)
                        if (
                            release.source not in catalog.sources
                            or key in seen
                            or not DATASET.fullmatch(release.file)
                            or not 0 < release.count <= 500000
                            or (catalog.sources[release.source].versioning == "airac")
                            != (release.cycle is not None)
                            or (release.cycle is not None and not CYCLE.fullmatch(release.cycle))
                        ):
                            raise _response("AeroTab published an inconsistent release entry.")
                        seen.add(key)
                        _status(release, _utc_today())
                except ValidationError as exc:
                    raise _response("AeroTab returned an unsupported catalog format.") from exc
                self._catalog = monotonic() + CATALOG_TTL, catalog
            return self._catalog[1].model_copy(deep=True)

    def search_airports(
        self, query: str, *, lang: Language = "en", limit: int = 8
    ) -> AirportSearch:
        """Search the combined AeroTab aerodrome directory by code or name."""
        query = _query(query, 2)
        params = {"q": query, "lang": lang, "limit": _limit(limit, 20)}
        if lang not in ("en", "ru"):
            raise _input("Language must be en or ru.")
        path = "/airport/search"
        data = self._json(path, params)
        items = data.get("results")
        if not isinstance(items, list):
            raise _response("Aerodrome search results are missing.")
        try:
            results = [
                AirportHit.model_validate({**item, "url": self._site_link(item["url"])})
                for item in items
                if item.get("entity") == "airport" and item.get("icao")
            ]
        except (AttributeError, KeyError, TypeError, ValidationError) as exc:
            raise _response("Aerodrome search result format is invalid.") from exc
        return AirportSearch(query=query, results=results, source_url=self._url(path, params))

    def airport(self, code: str) -> AirportCard:
        """Return published aerodrome facts, runway dimensions and communications."""
        code = code.strip().upper()
        if not ICAO.fullmatch(code):
            raise _input("Provide an ICAO or local aerodrome identifier.")
        path = "/airport/map-card"
        params = {"airport": code}
        data = self._json(path, params)
        try:
            if data.get("error") is not None:
                raise _response("AeroTab rejected the aerodrome request.")
            card = data["return"]
            p = card["properties"]
            runways = [
                Runway(
                    name=r["name"],
                    length_m=r.get("length"),
                    width_m=r.get("width"),
                    bearing_deg=r.get("bearing"),
                    surface=r.get("surface"),
                    lighted=r.get("lighted"),
                )
                for r in card["runways"]
            ]
            frequencies = [
                Frequency(
                    callsign=f.get("callsign"),
                    kind=f.get("comm_type"),
                    frequency_mhz=f["freq"],
                    reserve=f.get("reserve"),
                    remark=f.get("remark") or None,
                )
                for f in card["communications"]
                if f.get("freq") is not None and f["freq"] != ""
            ]
            return AirportCard(
                icao=p["icao"],
                iata=p.get("iata"),
                name=p["AirportName"],
                lat=p["lat"],
                lon=p["lon"],
                elevation_ft=p.get("elevation_ft"),
                source_label=p["source_label"],
                reported_airac=p.get("AIRAC"),
                source_url=self._url(path, params),
                catalog_url=self._site_link(p["catalog_url"]),
                runways=runways,
                communications=frequencies,
                editions={
                    section: [SectionEdition.model_validate(item) for item in items]
                    for section, items in (card.get("editions") or {}).items()
                },
            )
        except (KeyError, TypeError, AttributeError, ValidationError) as exc:
            raise _response("AeroTab returned an invalid aerodrome card.") from exc

    def _release(
        self, source: str, cycle: str | None, at: date | None
    ) -> tuple[Source, Release, date]:
        if cycle is not None and (not CYCLE.fullmatch(cycle) or at is not None):
            raise _input("Use a four-digit AIRAC cycle or one UTC date, or omit both.")
        catalog = self.catalog()
        profile = catalog.sources.get(source)
        if profile is None:
            raise AeroTabError("unknown_source", f"Unknown source: {source}.", 404)
        if profile.access != "public":
            raise AeroTabError(
                "restricted_source",
                f"{profile.name} release metadata is public. Its objects are available in AeroTab Online.",
                403,
            )
        day = at or _utc_today()
        releases = [release for release in catalog.releases if release.source == source]
        if profile.versioning == "snapshot":
            if cycle is not None or at is not None:
                raise _input("This source publishes a rolling snapshot. Omit cycle and at.")
            if releases:
                return profile, max(releases, key=lambda r: r.snapshot or date.min), day
        else:
            candidates = [
                release
                for release in releases
                if (
                    release.cycle == cycle
                    if cycle is not None
                    else _status(release, day) == "active"
                )
            ]
            if len(candidates) == 1:
                return profile, candidates[0], day
            if len(candidates) > 1:
                raise _response("More than one release applies to the requested UTC date.")
        raise AeroTabError("release_not_found", "No published release matches this selection.", 404)

    def _features(self, release: Release) -> list[dict[str, Any]]:
        with self._lock:
            cached = self._snapshots.get(release.file)
            if cached is not None:
                self._snapshots.move_to_end(release.file)
                return cached
            payload = self._json(MANIFEST, {"file": release.file})
            rows = payload.get("features")
            if (
                payload.get("type") != "FeatureCollection"
                or payload.get("source") != release.source
                or payload.get("cycle") != release.cycle
                or not isinstance(rows, list)
                or len(rows) != release.count
                or any(
                    not isinstance(row, dict)
                    or row.get("type") != "Feature"
                    or not isinstance(row.get("properties"), dict)
                    or not isinstance(row.get("geometry"), dict)
                    for row in rows
                )
            ):
                raise _response("The downloaded features do not match the selected release.")
            self._snapshots[release.file] = rows
            if len(self._snapshots) > 2:
                self._snapshots.popitem(last=False)
            return rows

    def release_rows(
        self, source: str, *, cycle: str | None = None, at: date | None = None
    ) -> tuple[Source, Release, date, list[dict[str, Any]]]:
        """Return the selected public release with its raw GeoJSON features."""
        profile, release, day = self._release(source, cycle, at)
        return profile, release, day, self._features(release)

    def search_features(
        self,
        source: str,
        query: str,
        *,
        cycle: str | None = None,
        at: date | None = None,
        kind: FeatureKind | None = None,
        limit: int = 20,
    ) -> FeatureSearch:
        """Search one exact public dataset and retain its release provenance."""
        query = _query(query, 1)
        limit = _limit(limit, 50)
        profile, release, day = self._release(source, cycle, at)
        if kind is not None and kind not in profile.capabilities:
            raise _input(f"{profile.name} does not publish features of type {kind}.")
        words = query.casefold().split()
        matches: list[tuple[int, dict[str, Any]]] = []
        for row in self._features(release):
            p = row["properties"]
            if kind is not None and p.get("kind") != kind:
                continue
            codes = [
                str(p[key]).casefold() for key in ("ident", "icao", "iata", "local") if p.get(key)
            ]
            if len(words) == 1 and words[0] in codes:
                rank = 0
            else:
                fields = [
                    *codes,
                    *(
                        str(p.get(key, "")).casefold()
                        for key in ("name", "from", "to", "municipality", "fir", "type")
                    ),
                ]
                text = " ".join(fields)
                if not all(word in text for word in words):
                    continue
                rank = 1 if any(code.startswith(words[0]) for code in codes) else 2
            matches.append((rank, row))
        matches.sort(key=lambda item: item[0])
        map_params = {"dataset": source}
        if release.cycle:
            map_params["airac"] = release.cycle
        return FeatureSearch(
            query=query,
            source=source,
            release=release,
            evaluated_on_utc=day,
            release_status=_status(release, day),
            data_url=self._url(MANIFEST, {"file": release.file}),
            map_url=self._url("/online/", map_params),
            journal_url=self._site_link(profile.journal),
            total=len(matches),
            results=[Feature.model_validate(row) for _, row in matches[:limit]],
        )

    def compare_airway(
        self, airway: str, from_cycle: str, to_cycle: str, *, limit: int = 25
    ) -> AirwayComparison:
        """Compare one AIP ENR 3 airway between two explicit AIRAC cycles."""
        airway = _query(airway, 1, 12).upper()
        limit = _limit(limit, 100)
        if not CYCLE.fullmatch(from_cycle) or not CYCLE.fullmatch(to_cycle):
            raise _input("Both AIRAC cycles must have four digits.")
        if from_cycle == to_cycle:
            raise _input("Select two different AIRAC cycles.")
        _, left, _ = self._release("aip-enr3", from_cycle, None)
        _, right, _ = self._release("aip-enr3", to_cycle, None)
        if left.effective_from >= right.effective_from:
            raise _input("The target AIRAC must follow the starting cycle.")
        before = self._airway_segments(airway, left)
        after = self._airway_segments(airway, right)
        if not before and not after:
            raise AeroTabError("airway_not_found", "Airway is absent from both AIP releases.", 404)
        changes = []
        for key in sorted(before.keys() | after.keys()):
            old = before.get(key) or {}
            new = after.get(key) or {}
            fields = {
                name: ValueChange(before=old.get(name), after=new.get(name))
                for name in sorted(old.keys() | new.keys())
                if old.get(name) != new.get(name)
            }
            if fields:
                segment = AirwaySegment(from_fix=key[0], to_fix=key[1], section=key[2] or None)
                operation = "added" if not old else "removed" if not new else "modified"
                changes.append(AirwayChange(segment=segment, change=operation, fields=fields))
        return AirwayComparison(
            airway=airway,
            from_release=left,
            to_release=right,
            total=len(changes),
            from_data_url=self._url(MANIFEST, {"file": left.file}),
            to_data_url=self._url(MANIFEST, {"file": right.file}),
            results=changes[:limit],
        )

    def _airway_segments(
        self, airway: str, release: Release
    ) -> dict[tuple[str, ...], dict[str, Any]]:
        segments = {}
        for row in self._features(release):
            p = row["properties"]
            if p.get("kind") != "airway" or p.get("ident") != airway:
                continue
            if not isinstance(p.get("from"), str) or not isinstance(p.get("to"), str):
                raise _response("An AIP airway segment has no published endpoint identifiers.")
            key = (p["from"], p["to"], str(p.get("section") or ""))
            fields = {
                name: value
                for name, value in p.items()
                if name
                not in {
                    "kind",
                    "ident",
                    "from",
                    "to",
                    "section",
                }
            }
            fields["geometry"] = row["geometry"]
            if key in segments and segments[key] != fields:
                raise AeroTabError(
                    "ambiguous_airway", "Several records share this airway segment identity.", 409
                )
            segments[key] = fields
        return segments
