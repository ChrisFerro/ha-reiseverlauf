"""
Stops and logbook figures of a manual export (docs/features/feat-03-export.md 5.7).

A period that holds exactly one recognised trip takes the stops and figures of the trip's automatic export, so
both exports show the same. Any other period gets the stops recorded in it and figures computed from the
logbook entries in it. The figures are those at export time; later logbook changes do not renew a manual export.
The module has no Home Assistant dependencies.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from custom_components.reiseverlauftracker.export import LogbookFigures, Stop

from .exports import ExportInfo
from .logbook import Logbook, LogbookEntry, costs_by_category, refill_totals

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

    None if the period touches no trip, several trips, only part of a trip or the running trip. `running_start`
    is the start of a trip that is still active; one that has ended but may be resumed already has its export.
    """
    if running_start is not None and running_start < end:
        return None
    overlapping = [i for i in exports if i.automatic and not i.is_tour and i.start < end and i.end > start]
    if len(overlapping) != 1:
        return None
    trip = overlapping[0]
    if trip.start >= start - TRIP_MATCH_TOLERANCE and trip.end <= end + TRIP_MATCH_TOLERANCE:
        return trip
    return None


def period_stops(
    logbook: Logbook, exports: Iterable[ExportInfo], start: datetime, end: datetime, min_duration: timedelta
) -> tuple[Stop, ...]:
    """
    Return the finished stops of at least `min_duration` that lie within the period, oldest first.

    The stops of the automatic trip exports come first: they outlast the logbook, which forgets old stops, and
    carry ferry marks set later. The logbook adds the stops of trips whose export has none.
    """
    found = {
        s.start: Stop(start=s.start, end=s.end, place=s.place, lat=s.lat, lon=s.lon, ferry=s.ferry)
        for s in logbook.stops
        if s.end is not None
    }
    found.update({s.start: s for i in exports if i.automatic and not i.is_tour for s in i.stops})
    return tuple(
        stop
        for _, stop in sorted(found.items())
        if start <= stop.start and stop.end <= end and stop.duration >= min_duration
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
    that time. Refills count if they were made within the period; travel costs if their trip started within it
    (give or take the tolerance, as for a covered trip), and costs without a trip if their day lies within it.
    """
    if not logbook.entries and not logbook.travel_costs:
        return None
    refills = refill_totals(logbook.entries_between(start, end))
    # A period ending at midnight does not touch the following day.
    last_moment = end - timedelta(microseconds=1) if end > start else end
    first, last = start.astimezone(tz).date(), last_moment.astimezone(tz).date()
    costs = costs_by_category(
        c
        for c in logbook.travel_costs
        if (start - TRIP_MATCH_TOLERANCE <= c.trip_start <= end if c.trip_start is not None else first <= c.day <= last)
    )
    return LogbookFigures(
        odometer_start_km=logbook.suggest_odometer(counter_start_m, until=start),
        odometer_end_km=logbook.suggest_odometer(counter_end_m, until=end),
        fuel_litres=refills.fuel_litres,
        fuel_cost=refills.fuel_cost,
        gas_litres=refills.gas_litres,
        gas_cost=refills.gas_cost,
        consumption_l_100km=logbook.average_consumption(until=end),
        travel_costs={category.value: amount for category, amount in costs.items()},
    )


def marker_entries(logbook: Logbook, start: datetime, end: datetime, covered: datetime | None) -> list[LogbookEntry]:
    """
    Return the entries whose refills get map symbols.

    Those of the covered trip that started at `covered`, its arrival included, or else those of the period.
    """
    return logbook.trip_entries(covered) if covered is not None else logbook.entries_between(start, end)
