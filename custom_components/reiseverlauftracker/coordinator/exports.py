"""
Export folders below the output directory and their metadata.

Every export lives in its own folder with an `export.json` that lists its files.
All functions here do blocking file I/O and must run in the executor.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, tzinfo
from enum import StrEnum
import json
from pathlib import Path
from typing import Any

from custom_components.reiseverlauftracker.export import BaseMapRef, ExportFile, LogbookFigures, MapProjection, Stop
from custom_components.reiseverlauftracker.export.tour import Night

from .trip_log import TrackCounters

METADATA_FILE = "export.json"
METADATA_VERSION = 1
LABEL_TITLE_LENGTH = 18
TOUR_LABEL = "Tour"
# Mark of a manual export in the export selection, by language of the instance (English for any other).
MANUAL_LABELS = {"de": "Manuell", "en": "Manual"}


class ExportKind(StrEnum):
    """What an export folder holds: one trip, or a tour of several trips (docs/features/feat-10-tour.md 6.1)."""

    TRIP = "reise"
    TOUR = "tour"


@dataclass(frozen=True, slots=True)
class TourMeta:
    """What only a tour stores in `export.json`: its trips, night places, costs and settings."""

    trips: tuple[str, ...] = ()
    """Folders of the trips the tour was made of."""
    nights: tuple[Night, ...] = ()
    end_place: str | None = None
    refill_countries: dict[str, str] = field(default_factory=dict)
    """Countries of the refills by logbook entry ID, looked up once."""
    title_given: bool = False
    """Whether the title was set by hand; a suggested title follows the night places."""
    scale: float | None = None
    costs: dict[str, Any] = field(default_factory=dict)
    estimate: dict[str, Any] | None = None

    @property
    def total_cost(self) -> float:
        """Return all costs paid during the tour."""
        return float(self.costs.get("kosten") or 0.0)

    def as_dict(self) -> dict[str, Any]:
        """Return the tour data as written to `export.json`."""
        return {
            "trips": list(self.trips),
            "nights": [night.as_dict() for night in self.nights],
            "end_place": self.end_place,
            "refill_countries": self.refill_countries,
            "title_given": self.title_given,
            "scale": self.scale,
            "costs": self.costs,
            "estimate": self.estimate,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TourMeta:
        """Rebuild the tour data from `as_dict()` output."""
        return cls(
            trips=tuple(data.get("trips", ())),
            nights=tuple(Night.from_dict(n) for n in data.get("nights", ())),
            end_place=data.get("end_place"),
            refill_countries=dict(data.get("refill_countries") or {}),
            title_given=data.get("title_given", False),
            scale=data.get("scale"),
            costs=dict(data.get("costs") or {}),
            estimate=data.get("estimate"),
        )


@dataclass(frozen=True, slots=True)
class ExportInfo:
    """What one export folder contains; also the "last trip" shown by the entities."""

    folder: str
    title: str
    start: datetime
    end: datetime
    distance_km: float
    driving_time: timedelta
    files: dict[ExportFile, str]
    stats_text: str
    automatic: bool
    departure: datetime | None = None
    arrival: datetime | None = None
    stops: tuple[Stop, ...] = ()
    logbook: LogbookFigures | None = None
    counter_start: TrackCounters | None = None
    # ISO codes of the countries the trip passed; None until they were looked up.
    countries: tuple[str, ...] | None = None
    # When statistics and composite were last renewed after a logbook change; None if never.
    updated: datetime | None = None
    kind: ExportKind = ExportKind.TRIP
    tour: TourMeta | None = None
    base_map: BaseMapRef | None = None
    """Map without symbols; not one of `files`, so it is neither offered for download nor announced."""
    arrival_stay: str | None = None
    """Camp site or pitch at the arrival, if the trip ended on one (docs/features/feat-12-kartensymbole.md 5.7)."""
    ferry_km: float = 0.0
    """Distance on ferries, not part of `distance_km` (docs/features/feat-12-kartensymbole.md 5.10)."""
    ferry_time: timedelta = timedelta()
    covered_trip: datetime | None = None
    """Start of the recognised trip whose stops and figures a manual export took over (feat-03 5.7)."""

    @property
    def is_tour(self) -> bool:
        """Return whether the export is a tour rather than a single trip."""
        return self.kind is ExportKind.TOUR

    def label(self, tz: tzinfo, language: str = "de") -> str:
        """
        Return the short unique name shown in the export selection: start, a mark and the shortened title.

        A tour is marked "Tour", a manual export "Manuell" (or "Manual"); a trip detected automatically has no mark.
        """
        title = self.title if len(self.title) <= LABEL_TITLE_LENGTH else f"{self.title[: LABEL_TITLE_LENGTH - 1]}…"
        if self.is_tour:
            local_start, local_end = self.start.astimezone(tz), self.end.astimezone(tz)
            return f"{local_start:%d.%m.}–{local_end:%d.%m.%y} · {TOUR_LABEL} · {title}"
        start = f"{self.start.astimezone(tz):%d.%m.%y %H:%M}"
        if not self.automatic:
            return f"{start} · {MANUAL_LABELS.get(language.split('-', maxsplit=1)[0], MANUAL_LABELS['en'])} · {title}"
        return f"{start} · {title}"

    @property
    def duration(self) -> timedelta:
        """Return the time from start to end."""
        return self.end - self.start

    def as_dict(self) -> dict[str, Any]:
        """Return the metadata as written to `export.json`."""
        return {
            "version": METADATA_VERSION,
            "title": self.title,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "distance_km": self.distance_km,
            "driving_time_s": self.driving_time.total_seconds(),
            "files": {kind.value: name for kind, name in self.files.items()},
            "stats_text": self.stats_text,
            "automatic": self.automatic,
            "departure": self.departure.isoformat() if self.departure else None,
            "arrival": self.arrival.isoformat() if self.arrival else None,
            "stops": [
                {
                    "start": s.start.isoformat(),
                    "end": s.end.isoformat(),
                    "place": s.place,
                    "lat": s.lat,
                    "lon": s.lon,
                    "ferry": s.ferry,
                }
                for s in self.stops
            ],
            "logbook": self.logbook.as_dict() if self.logbook else None,
            "counter_start": self.counter_start.as_dict() if self.counter_start else None,
            "countries": list(self.countries) if self.countries is not None else None,
            "updated": self.updated.isoformat() if self.updated else None,
            "art": self.kind.value,
            "tour": self.tour.as_dict() if self.tour else None,
            "base_map": (
                {"name": self.base_map.name, "projection": self.base_map.projection.as_dict()}
                if self.base_map
                else None
            ),
            "arrival_stay": self.arrival_stay,
            "ferry_km": self.ferry_km,
            "ferry_time_s": self.ferry_time.total_seconds(),
            "covered_trip": self.covered_trip.isoformat() if self.covered_trip else None,
        }

    @classmethod
    def from_dict(cls, folder: str, data: dict[str, Any]) -> ExportInfo:
        """Rebuild the info from `export.json` of `folder`."""
        return cls(
            folder=folder,
            title=data["title"],
            start=datetime.fromisoformat(data["start"]),
            end=datetime.fromisoformat(data["end"]),
            distance_km=data["distance_km"],
            driving_time=timedelta(seconds=data["driving_time_s"]),
            files={ExportFile(kind): name for kind, name in data["files"].items() if kind in set(ExportFile)},
            stats_text=data["stats_text"],
            automatic=data.get("automatic", False),
            departure=_optional_datetime(data.get("departure")),
            arrival=_optional_datetime(data.get("arrival")),
            stops=tuple(
                Stop(
                    start=datetime.fromisoformat(s["start"]),
                    end=datetime.fromisoformat(s["end"]),
                    place=s.get("place"),
                    lat=s.get("lat"),
                    lon=s.get("lon"),
                    ferry=s.get("ferry", False),
                )
                for s in data.get("stops", [])
            ),
            logbook=LogbookFigures.from_dict(data["logbook"]) if data.get("logbook") else None,
            counter_start=TrackCounters.from_dict(data["counter_start"]) if data.get("counter_start") else None,
            countries=tuple(data["countries"]) if data.get("countries") is not None else None,
            updated=_optional_datetime(data.get("updated")),
            kind=ExportKind(data.get("art") or ExportKind.TRIP),
            tour=TourMeta.from_dict(data["tour"]) if data.get("tour") else None,
            base_map=_base_map(data.get("base_map")),
            arrival_stay=data.get("arrival_stay"),
            ferry_km=data.get("ferry_km") or 0.0,
            ferry_time=timedelta(seconds=data.get("ferry_time_s") or 0),
            covered_trip=_optional_datetime(data.get("covered_trip")),
        )


def _base_map(data: Any) -> BaseMapRef | None:
    if not isinstance(data, dict):
        return None
    try:
        return BaseMapRef(str(data["name"]), MapProjection.from_dict(data["projection"]))
    except KeyError, TypeError, ValueError:
        return None


def _optional_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def write_metadata(base: Path, info: ExportInfo) -> None:
    """Write `export.json` into the folder of `info`."""
    (base / info.folder / METADATA_FILE).write_text(json.dumps(info.as_dict(), ensure_ascii=False), encoding="utf-8")


def existing_files(base: Path, info: ExportInfo) -> dict[ExportFile, str]:
    """Return the files of an export that are still there."""
    return {kind: name for kind, name in info.files.items() if (base / info.folder / name).is_file()}


def set_countries(base: Path, folder: str, countries: tuple[str, ...]) -> ExportInfo | None:
    """Store the countries of a trip in its `export.json`; return the new info, or None without metadata."""
    info = read_export(base, folder)
    if info is None:
        return None
    info = replace(info, countries=countries)
    write_metadata(base, info)
    return info


def read_raw(base: Path, info: ExportInfo) -> dict[str, Any] | None:
    """Return the raw data (`TripLog.as_dict()`) of an export, or None if it has none or it is unreadable."""
    if ExportFile.RAW not in info.files:
        return None
    try:
        data = json.loads((base / info.folder / info.files[ExportFile.RAW]).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    return data if isinstance(data, dict) else None


def write_raw(base: Path, info: ExportInfo, raw: dict[str, Any]) -> None:
    """Replace the raw data of an export, e.g. after a stop was marked as ferry crossing."""
    path = base / info.folder / info.files[ExportFile.RAW]
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(raw), encoding="utf-8")
    tmp.replace(path)


def read_export(base: Path, folder: str) -> ExportInfo | None:
    """Return the export in `folder`, or None if it has no readable metadata."""
    try:
        data = json.loads((base / folder / METADATA_FILE).read_text(encoding="utf-8"))
        return ExportInfo.from_dict(folder, data)
    except OSError, ValueError, KeyError, TypeError:
        return None


def list_exports(base: Path) -> list[ExportInfo]:
    """Return all exports below `base`, newest trip first."""
    if not base.is_dir():
        return []
    exports = [info for path in base.iterdir() if path.is_dir() and (info := read_export(base, path.name))]
    return sorted(exports, key=lambda info: info.start, reverse=True)


def remove_files(base: Path, folder: str, kinds: set[ExportFile]) -> ExportInfo | None:
    """
    Delete the listed file kinds of one export; the folder goes when nothing is left.

    Only files named in the metadata are touched, never anything else in the folder.

    Returns:
        The remaining export, or None once it is gone completely.

    """
    info = read_export(base, folder)
    if info is None:
        return None
    path = base / info.folder
    for kind in kinds & info.files.keys():
        (path / info.files[kind]).unlink(missing_ok=True)
    remaining = {kind: name for kind, name in info.files.items() if kind not in kinds}
    base_map = info.base_map
    if base_map is not None and (ExportFile.MAP in kinds or not remaining):
        # The base map belongs to the map (docs/features/feat-12-kartensymbole.md 6.5).
        (path / base_map.name).unlink(missing_ok=True)
        base_map = None
    if not remaining:
        (path / METADATA_FILE).unlink(missing_ok=True)
        if not any(path.iterdir()):
            path.rmdir()
        return None
    updated = replace(info, files=remaining, base_map=base_map)
    write_metadata(base, updated)
    return updated
