"""Tests for the stops and logbook figures of a manual export."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from custom_components.reiseverlauftracker.coordinator.exports import ExportInfo
from custom_components.reiseverlauftracker.coordinator.logbook import (
    CostCategory,
    Logbook,
    Occasion,
    RecordedStop,
    Refill,
)
from custom_components.reiseverlauftracker.coordinator.manual_export import (
    covered_trip,
    marker_entries,
    period_figures,
    period_stops,
)
from custom_components.reiseverlauftracker.export import LogbookFigures, Stop

pytestmark = pytest.mark.unit

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
MIN_STOP = timedelta(minutes=5)


def at(minutes: float) -> datetime:
    """Return T0 plus `minutes`."""
    return T0 + timedelta(minutes=minutes)


def trip(start: float, end: float, *, automatic: bool = True) -> ExportInfo:
    """Return an export of a trip from `start` to `end` minutes after T0."""
    return ExportInfo(
        folder=f"trip-{start}",
        title="Rückreise",
        start=at(start),
        end=at(end),
        distance_km=100.0,
        driving_time=timedelta(minutes=end - start),
        files={},
        stats_text="",
        automatic=automatic,
        stops=(Stop(at(start + 30), at(start + 50), place="Rasthof"),),
        logbook=LogbookFigures(odometer_start_km=34000, odometer_end_km=34100, fuel_litres=60),
    )


def test_trip_within_the_period_is_covered_with_some_margin() -> None:
    return_trip = trip(0, 180)
    exports = [trip(-2000, -1800), return_trip, trip(2000, 2100)]

    assert covered_trip(exports, at(-15), at(200)) is return_trip
    # A few minutes cut off at either end still count as the whole trip.
    assert covered_trip(exports, at(4), at(176)) is return_trip


@pytest.mark.parametrize(
    ("start", "end"),
    [
        pytest.param(30, 120, id="part of the trip"),
        pytest.param(-2100, 200, id="two trips"),
        pytest.param(300, 400, id="no trip"),
    ],
)
def test_other_periods_are_not_covered(start: float, end: float) -> None:
    exports = [trip(-2000, -1800), trip(0, 180)]

    assert covered_trip(exports, at(start), at(end)) is None


def test_manual_exports_and_the_running_trip_are_no_recognised_trip() -> None:
    assert covered_trip([trip(0, 180, automatic=False)], at(-10), at(200)) is None
    assert covered_trip([trip(0, 180)], at(-10), at(300), running_start=at(250)) is None


def test_period_stops_are_the_finished_ones_of_minimum_duration() -> None:
    book = Logbook()
    for start, end in ((10, 12), (30, 50), (90, 95), (170, None)):
        book.record_stop(
            RecordedStop(trip_start=T0, start=at(start), distance_counter_m=0, end=at(end) if end else None)
        )
    book.record_stop(RecordedStop(trip_start=at(-100), start=at(-60), distance_counter_m=0, end=at(-40)))

    stops = period_stops(book, [], at(0), at(180), MIN_STOP)

    assert [(s.start, s.end) for s in stops] == [(at(30), at(50)), (at(90), at(95))]


def test_period_stops_include_those_of_trip_exports_the_logbook_forgot() -> None:
    book = Logbook()
    book.record_stop(RecordedStop(trip_start=T0, start=at(30), distance_counter_m=0, end=at(50)))
    # The export knows the stop as a ferry crossing, marked after the logbook stored it.
    return_trip = replace(trip(0, 180), stops=(Stop(at(30), at(50), place="Rasthof", ferry=True),))
    older = replace(trip(-2000, -1800), stops=(Stop(at(-1900), at(-1880), place="Kassel"),))

    stops = period_stops(book, [older, return_trip], at(-2100), at(200), MIN_STOP)

    assert [(s.start, s.ferry) for s in stops] == [(at(-1900), False), (at(30), True)]


def test_travel_costs_of_a_trip_started_just_before_the_period_count() -> None:
    book = Logbook()
    book.add(at(-60), Occasion.MANUAL, odometer_km=34000)
    book.add_travel_cost(date(2026, 12, 6), CostCategory.TOLL, 25.0, trip_start=at(-2))
    book.add_travel_cost(date(2026, 12, 6), CostCategory.TOLL, 9.0, trip_start=at(-20))

    figures = period_figures(book, at(0), at(180), UTC, counter_start_m=0, counter_end_m=1000)

    assert figures is not None
    assert figures.travel_costs == {"maut": 25.0}


def test_period_figures_from_the_entries_in_the_period() -> None:
    book = Logbook()
    book.add(at(-60), Occasion.TRIP_START, odometer_km=34000)
    book.set_running_trip(20_000)
    book.add(at(40), Occasion.STOP, fuel=Refill(50, 90.0), gas=Refill(10, 12.5))
    book.add(at(500), Occasion.STOP, fuel=Refill(30, 50.0))
    book.add_travel_cost(date(2026, 12, 6), CostCategory.TOLL, 25.0, trip_start=at(0))
    book.add_travel_cost(date(2026, 12, 6), CostCategory.PITCH, 18.0)
    book.add_travel_cost(date(2026, 12, 1), CostCategory.TOLL, 9.0, trip_start=at(-7200))

    figures = period_figures(book, at(0), at(180), UTC, counter_start_m=5_000, counter_end_m=120_000)

    assert figures is not None
    assert (figures.odometer_start_km, figures.odometer_end_km) == (34005, 34120)
    assert (figures.fuel_litres, figures.fuel_cost) == (50, 90.0)
    assert (figures.gas_litres, figures.gas_cost) == (10, 12.5)
    assert figures.travel_costs == {"maut": 25.0, "stellplatz": 18.0}


def test_no_period_figures_without_a_logbook() -> None:
    assert period_figures(Logbook(), at(0), at(180), UTC, counter_start_m=0, counter_end_m=1000) is None


def test_marker_entries_are_those_of_the_covered_trip_including_its_arrival() -> None:
    book = Logbook()
    arrival = book.add(at(200), Occasion.STOP, trip_start=T0, fuel=Refill(40))
    within = book.add(at(60), Occasion.MANUAL, fuel=Refill(10))

    assert marker_entries(book, at(0), at(180), T0) == [arrival]
    assert marker_entries(book, at(0), at(180), None) == [within]


def test_period_ending_at_midnight_leaves_out_costs_of_the_next_day() -> None:
    book = Logbook()
    book.add_travel_cost(date(2026, 12, 6), CostCategory.PITCH, 18.0)
    book.add_travel_cost(date(2026, 12, 7), CostCategory.PITCH, 22.0)
    midnight = datetime(2026, 12, 7, tzinfo=UTC)

    figures = period_figures(book, at(0), midnight, UTC, counter_start_m=0, counter_end_m=1000)

    assert figures is not None
    assert figures.travel_costs == {"stellplatz": 18.0}
