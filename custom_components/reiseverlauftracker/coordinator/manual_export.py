"""
Stops, logbook figures and map symbols of a manual export (docs/features/feat-03-export.md 5.7).

A period that holds exactly one recognised trip takes the stops and figures of the trip's automatic export, so
both exports show the same. Any other period gets the stops recorded in it and figures computed from the
logbook entries in it. The figures are those at export time; later logbook changes do not renew a manual export.
The module has no Home Assistant dependencies.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from custom_components.reiseverlauftracker.export import LogbookFigures, MapMarker, Stop, TrackPoint

from .exports import ExportInfo
from .logbook import CostCategory, Logbook, LogbookEntry
from .map_symbols import trip_markers

# A trip counts as within the period if it starts or ends at most this much outside of it.
TRIP_MATCH_TOLERANCE = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class ManualContent:
    """What a manual export shows besides the track."""

    stops: tuple[Stop, ...] = ()
    logbook: LogbookFigures | None = None
    trip: ExportInfo | None = None
    """The automatic export of the trip the period holds, if any."""


def covered_trip(
    exports: Iterable[ExportInfo], start: datetime, end: datetime, running_start: datetime | None = None
) -> ExportInfo | None:
    """
    Return the automatic export of the one trip that lies within the period, give or take the tolerance.

    None if the period touches no trip, several trips, only part of a trip or the running trip. A trip that may
    still be resumed after its end already has its export and counts as that export.
    """
    trips = [i for i in exports if i.automatic and not i.is_tour]
    exported = running_start is not None and any(i.start == running_start for i in trips)
    if running_start is not None and running_start < end and not exported:
        return None
    overlapping = [i for i in trips if i.start < end and i.end > start]
    if len(overlapping) != 1:
        return None
    trip = overlapping[0]
    if trip.start >= start - TRIP_MATCH_TOLERANCE and trip.end <= end + TRIP_MATCH_TOLERANCE:
        return trip
    return None


def period_stops(logbook: Logbook, start: datetime, end: datetime, min_duration: timedelta) -> tuple[Stop, ...]:
    """Return the finished stops of at least `min_duration` that lie within the period, oldest first."""
    return tuple(
        Stop(start=s.start, end=s.end, place=s.place, lat=s.lat, lon=s.lon, ferry=s.ferry)
        for s in sorted(logbook.stops, key=lambda s: s.start)
        if s.end is not None and start <= s.start and s.end <= end and s.end - s.start >= min_duration
    )


def period_figures(
    logbook: Logbook,
    start: datetime,
    end: datetime,
    tz: tzinfo,
    *,
    counter_start_m: float,
    counter_end_m: float,
) -> LogbookFigures | None:
    """
    Return the logbook figures of a period, or None while the logbook and its costs are empty.

    The odometer at both ends is carried forward from the last reading before it by the distance counters at
    that time. Refills count if they were made within the period; travel costs if their trip started within it,
    and costs without a trip if their day lies within it.
    """
    if not logbook.entries and not logbook.travel_costs:
        return None
    entries = logbook.entries_between(start, end)
    fuel = [e.fuel for e in entries if e.fuel is not None]
    gas = [e.gas for e in entries if e.gas is not None]
    first, last = start.astimezone(tz).date(), end.astimezone(tz).date()
    sums: dict[CostCategory, float] = {}
    for cost in logbook.travel_costs:
        inside = start <= cost.trip_start <= end if cost.trip_start is not None else first <= cost.day <= last
        if inside:
            sums[cost.category] = sums.get(cost.category, 0.0) + cost.amount
    return LogbookFigures(
        odometer_start_km=logbook.suggest_odometer(counter_start_m, until=start),
        odometer_end_km=logbook.suggest_odometer(counter_end_m, until=end),
        fuel_litres=sum(r.litres for r in fuel),
        fuel_cost=sum(r.amount or 0.0 for r in fuel),
        gas_litres=sum(r.litres for r in gas),
        gas_cost=sum(r.amount or 0.0 for r in gas),
        consumption_l_100km=logbook.average_consumption(until=end),
        travel_costs={c.value: sums[c] for c in CostCategory if c in sums},
    )


def marker_entries(logbook: Logbook, start: datetime, end: datetime, trip: ExportInfo | None) -> list[LogbookEntry]:
    """Return the entries whose refills get map symbols: those of the trip, its arrival included, or of the period."""
    return logbook.trip_entries(trip.start) if trip is not None else logbook.entries_between(start, end)


def manual_markers(
    logbook: Logbook, content: ManualContent, start: datetime, end: datetime, points: Sequence[TrackPoint]
) -> tuple[MapMarker, ...]:
    """Return the map symbols of a manual export: its stops and the refills of the trip or period."""
    return trip_markers(content.stops, marker_entries(logbook, start, end, content.trip), points)
