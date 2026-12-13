"""Tests for the export that runs when a trip ends."""

from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from PIL import Image
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_capture_events, async_fire_time_changed

from custom_components.reiseverlauftracker.const import EVENT_TRIP_ENDED, SECTION_EXPORT
from custom_components.reiseverlauftracker.coordinator import ReiseverlaufDataUpdateCoordinator
from custom_components.reiseverlauftracker.coordinator.logbook import FormField, Occasion
from custom_components.reiseverlauftracker.coordinator.models import TripStatus
from custom_components.reiseverlauftracker.coordinator.trip_log import TrackCounters
from custom_components.reiseverlauftracker.export import ExportFile, MarkerKind
from custom_components.reiseverlauftracker.export.symbols import COLORS
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

DPLUS = "sensor.camper_dplus"
TRACKER = "device_tracker.camper_gps"
SPEED = "sensor.camper_speed"
ALTITUDE = "sensor.camper_altitude"
METRES_PER_DEGREE_LAT = 111195.0


def set_position(hass: HomeAssistant, metres_north: float) -> None:
    """Move the tracker `metres_north` of the start point."""
    hass.states.async_set(
        TRACKER,
        "not_home",
        {"latitude": 50.0 + metres_north / METRES_PER_DEGREE_LAT, "longitude": 8.0, "gps_accuracy": 10},
    )


async def advance(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    """Move the clock forward and run the timers and tasks that became due."""
    freezer.tick(delta)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> ReiseverlaufDataUpdateCoordinator:
    """Set up the integration with the vehicle parked and D+ off."""
    hass.states.async_set(DPLUS, "OFF")
    set_position(hass, 0)
    hass.states.async_set(SPEED, "0")
    hass.states.async_set(ALTITUDE, "100.0")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinator


async def drive(hass: HomeAssistant, freezer: FrozenDateTimeFactory, start_m: float, metres: float) -> None:
    """Drive `metres` north from `start_m` with D+ on, then switch D+ off."""
    hass.states.async_set(DPLUS, "ON")
    for step in range(1, 11):
        await advance(hass, freezer, timedelta(minutes=1))
        hass.states.async_set(SPEED, str(50 + step))
        hass.states.async_set(ALTITUDE, str(100 + 10 * step))
        set_position(hass, start_m + metres * step / 10)
    await advance(hass, freezer, timedelta(minutes=1))
    hass.states.async_set(SPEED, "0")
    hass.states.async_set(DPLUS, "OFF")
    await hass.async_block_till_done()


async def test_ended_trip_is_exported_and_announced(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    media_dir: Path,
) -> None:
    hass.config.language = "de"
    events = async_capture_events(hass, EVENT_TRIP_ENDED)
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)

    await advance(hass, freezer, timedelta(minutes=60))

    assert coordinator.data.status is TripStatus.MERGEABLE
    info = coordinator.data.last_export
    assert info is not None
    assert info.title.startswith("Startort – Zielort, ")
    assert info.distance_km == pytest.approx(5.0, rel=0.01)
    folder = media_dir / "reiseverlauf" / info.folder
    # The base map lies beside the files, but is not one of them (no download, not in the event).
    assert info.base_map is not None
    assert info.base_map.name not in info.files.values()
    assert sorted(p.name for p in folder.iterdir()) == sorted([*info.files.values(), info.base_map.name, "export.json"])
    assert {kind.value for kind in info.files} == {"composite", "map", "profile", "gpx", "stats", "raw"}

    assert len(events) == 1
    data = events[0].data
    assert data["entry_id"] == config_entry.entry_id
    assert data["titel"] == info.title
    assert data["fortgesetzt"] is False
    assert data["strecke_km"] == pytest.approx(5.0, abs=0.1)
    assert data["gesamtbild"] == str(folder / info.files[next(k for k in info.files if k.value == "composite")])
    assert data["gesamtbild_url"].startswith(f"/media/local/reiseverlauf/{info.folder}/")
    assert {f["typ"] for f in data["dateien"]} == {kind.value for kind in info.files}
    assert "Strecke" in data["statistik"]
    json.dumps(data)


async def test_merged_trip_replaces_previous_export(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    media_dir: Path,
) -> None:
    events = async_capture_events(hass, EVENT_TRIP_ENDED)
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=60))
    first = coordinator.data.last_export

    await drive(hass, freezer, 5000, 5000)
    await advance(hass, freezer, timedelta(minutes=60))

    second = coordinator.data.last_export
    assert first is not None
    assert second is not None
    assert second.folder == first.folder
    assert second.distance_km == pytest.approx(10.0, rel=0.01)
    assert [e.data["fortgesetzt"] for e in events] == [False, True]
    assert len(list((media_dir / "reiseverlauf").iterdir())) == 1


async def test_date_title_without_place_lookup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    entry_data: dict,
    geocode: AsyncMock,
) -> None:
    hass.config.language = "de"
    entry = MockConfigEntry(
        domain="reiseverlauftracker",
        unique_id=TRACKER,
        data=entry_data,
        options={SECTION_EXPORT: {"place_names": False}},
    )
    coordinator = await setup(hass, entry)
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=60))

    assert coordinator.data.last_export is not None
    assert coordinator.data.last_export.title.startswith("Wohnmobil ")
    geocode.assert_not_called()


async def test_failed_export_shows_error_until_next_trip(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)

    with patch(
        "custom_components.reiseverlauftracker.coordinator.export_runner.export_trip",
        side_effect=OSError("disk full"),
    ):
        await advance(hass, freezer, timedelta(minutes=60))

    assert coordinator.data.status is TripStatus.ERROR

    hass.states.async_set(DPLUS, "ON")
    await hass.async_block_till_done()
    assert coordinator.data.status is TripStatus.DRIVING


async def test_last_export_is_loaded_after_restart(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=60))
    exported = coordinator.data.last_export

    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.runtime_data.coordinator.data.last_export == exported


async def test_stops_are_tracked_live_and_listed_in_the_export(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    hass.config.language = "de"
    events = async_capture_events(hass, EVENT_TRIP_ENDED)
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)

    await advance(hass, freezer, timedelta(minutes=2))
    await advance(hass, freezer, timedelta(minutes=4))
    assert [(s.place, s.end) for s in coordinator.data.stops] == [("Zielort", None)]

    await advance(hass, freezer, timedelta(minutes=4))
    await drive(hass, freezer, 5000, 5000)
    await advance(hass, freezer, timedelta(minutes=60))

    stops = events[0].data["halte"]
    assert [(s["ort"], s["dauer_min"]) for s in stops] == [("Zielort", 10)]
    assert "Halte:\n  Zielort" in events[0].data["statistik"]
    assert coordinator.data.last_export is not None
    assert len(coordinator.data.last_export.stops) == 1


async def test_short_stops_are_not_listed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    events = async_capture_events(hass, EVENT_TRIP_ENDED)
    await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=2))
    await drive(hass, freezer, 5000, 5000)
    await advance(hass, freezer, timedelta(minutes=60))

    assert events[0].data["halte"] == []


async def test_pause_time_and_average_update_while_standing(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)
    data = coordinator.data
    assert data.average_kmh == pytest.approx(30.0, rel=0.01)
    assert data.driving_time == timedelta(minutes=10)
    pause = data.pause_time
    assert pause is not None

    await advance(hass, freezer, timedelta(minutes=5))

    assert coordinator.data.pause_time == pause + timedelta(minutes=5)


async def test_export_contains_the_logbook_of_the_trip(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    media_dir: Path,
) -> None:
    hass.config.language = "de"
    events = async_capture_events(hass, EVENT_TRIP_ENDED)
    coordinator = await setup(hass, config_entry)
    keeper = coordinator.logbook
    keeper.logbook.add(dt_util.utcnow(), Occasion.MANUAL, odometer_km=34299, fuel_percent=50)
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=6))
    assert keeper.pending is not None
    assert keeper.pending.occasion is Occasion.STOP
    keeper.set_field(FormField.FUEL_LITRES, 40)
    keeper.set_field(FormField.FUEL_AMOUNT, 70)
    await coordinator.async_save_logbook_form()

    await advance(hass, freezer, timedelta(minutes=60))

    info = coordinator.data.last_export
    assert info is not None
    assert info.logbook is not None
    assert info.logbook.odometer_end_km == 34304
    assert info.logbook.fuel_litres == 40
    assert "Kosten:          70,00 €" in info.stats_text
    stored = json.loads((media_dir / "reiseverlauf" / info.folder / "export.json").read_text(encoding="utf-8"))
    assert stored["logbook"]["kilometerstand_ende"] == 34304
    assert events[0].data["fahrtenbuch"]["kosten"] == 70

    # A manual export of the whole trip, still within the merge window, shows the same (feat-03 5.7).
    assert coordinator.data.status is TripStatus.MERGEABLE
    log = await coordinator.async_raw_log(info)
    assert log is not None
    payload = await coordinator.async_export_period(
        log.export_inputs(),
        info.start - timedelta(minutes=2),
        info.end + timedelta(minutes=2),
        coordinator.settings,
        "M",
    )
    assert payload["fahrtenbuch"] == events[0].data["fahrtenbuch"]
    # The covered trip is stored, so a later redraw keeps the decision of export time.
    manual = next(i for i in coordinator.exports if not i.automatic)
    assert manual.covered_trip == info.start


async def test_short_stops_are_remembered_with_counters_for_late_entries(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    media_dir: Path,
    geocode: AsyncMock,
) -> None:
    coordinator = await setup(hass, config_entry)
    book = coordinator.logbook.logbook
    await drive(hass, freezer, 0, 5000)
    assert coordinator.log is not None
    trip_start = coordinator.log.start
    assert coordinator.log.counter_start == TrackCounters(0, 0, 0)

    await advance(hass, freezer, timedelta(minutes=2))
    [short] = book.stops
    assert short.trip_start == trip_start
    assert short.end is None
    assert short.distance_counter_m == pytest.approx(5000, abs=1)
    assert short.ascent_counter_m == 100
    geocode.reset_mock()

    await drive(hass, freezer, 5000, 5000)
    await advance(hass, freezer, timedelta(minutes=60))
    await advance(hass, freezer, timedelta(seconds=5))

    first, last = book.stops_of_trip(trip_start)
    assert first.start == short.start
    assert first.end is not None
    assert first.is_short(timedelta(minutes=5), dt_util.utcnow())
    assert first.place == "Zielort"
    assert last.end is None
    assert last.distance_counter_m == pytest.approx(10_000, abs=1)
    info = coordinator.data.last_export
    assert info is not None
    assert info.stops == ()
    assert info.counter_start == TrackCounters(0, 0, 0)
    metadata = json.loads((media_dir / "reiseverlauf" / info.folder / "export.json").read_text())
    assert metadata["counter_start"] == {"distance_m": 0, "ascent_m": 0, "descent_m": 0}


async def test_old_stops_are_pruned_at_start(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=60))
    assert len(coordinator.logbook.logbook.stops) == 1
    await coordinator.logbook.async_save_now()
    await hass.config_entries.async_unload(config_entry.entry_id)

    freezer.tick(timedelta(days=121))
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.runtime_data.coordinator.logbook.logbook.stops == []


async def test_countries_of_the_trip_are_looked_up_after_the_export(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory, media_dir: Path
) -> None:
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 10_000)
    await advance(hass, freezer, timedelta(minutes=60))
    await advance(hass, freezer, timedelta(seconds=5))

    info = coordinator.data.last_export
    assert info is not None
    assert info.countries == ("DE", "AT")
    assert coordinator.exports[0].countries == ("DE", "AT")
    metadata = json.loads((media_dir / "reiseverlauf" / info.folder / "export.json").read_text())
    assert metadata["countries"] == ["DE", "AT"]


async def test_countries_of_an_older_export_are_looked_up_once_when_needed(
    hass: HomeAssistant, config_entry: MockConfigEntry, freezer: FrozenDateTimeFactory, media_dir: Path
) -> None:
    coordinator = await setup(hass, config_entry)
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=60))
    await advance(hass, freezer, timedelta(seconds=5))
    info = coordinator.data.last_export
    assert info is not None
    path = media_dir / "reiseverlauf" / info.folder / "export.json"
    metadata = json.loads(path.read_text())
    metadata.pop("countries")
    path.write_text(json.dumps(metadata))

    # After a restart, the country selection of the travel costs form asks for the countries of the chosen trip.
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    coordinator = config_entry.runtime_data.coordinator

    assert coordinator.exports[0].countries == ("DE",)
    assert json.loads(path.read_text())["countries"] == ["DE"]
    with patch("custom_components.reiseverlauftracker.coordinator.country_finder.async_country") as lookup:
        coordinator.countries.ensure(replace(coordinator.exports[0], countries=None))
        await hass.async_block_till_done(wait_background_tasks=True)
    lookup.assert_not_called()


def symbol_share(image: Image.Image, x: float, y: float, color: str, tolerance: int = 40) -> float:
    """Return the share of pixels close to `color` around a point of the map."""
    rgb = tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))
    pixels = (
        image.convert("RGB").crop((round(x) - 10, round(y) - 10, round(x) + 10, round(y) + 10)).get_flattened_data()
    )
    near = [p for p in pixels if all(abs(a - b) <= tolerance for a, b in zip(p, rgb, strict=True))]
    return len(near) / len(pixels)


async def test_map_shows_refill_instead_of_stop_and_the_pitch_at_the_arrival(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    media_dir: Path,
    camp_site: AsyncMock,
) -> None:
    hass.config.language = "de"
    camp_site.return_value = "Camping Seeblick"
    coordinator = await setup(hass, config_entry)
    keeper = coordinator.logbook
    await drive(hass, freezer, 0, 5000)
    await advance(hass, freezer, timedelta(minutes=6))
    keeper.set_field(FormField.FUEL_LITRES, 40)
    keeper.set_field(FormField.FUEL_AMOUNT, 70)
    await coordinator.async_save_logbook_form()
    await advance(hass, freezer, timedelta(minutes=4))
    await drive(hass, freezer, 5000, 5000)

    await advance(hass, freezer, timedelta(minutes=60))

    info = coordinator.data.last_export
    assert info is not None
    assert info.arrival_stay == "Camping Seeblick"
    assert "Stellplatz:      Camping Seeblick" in info.stats_text
    assert [(round(s.lat or 0, 4), s.lon) for s in info.stops] == [(round(50.0 + 5000 / METRES_PER_DEGREE_LAT, 4), 8.0)]
    folder = media_dir / "reiseverlauf" / info.folder
    stored = json.loads((folder / "export.json").read_text(encoding="utf-8"))
    assert stored["arrival_stay"] == "Camping Seeblick"
    assert info.base_map is not None
    assert stored["base_map"]["name"] == info.base_map.name
    projection = info.base_map.projection
    with Image.open(folder / info.files[ExportFile.MAP]) as image:
        stop = projection.to_px(50.0 + 5000 / METRES_PER_DEGREE_LAT, 8.0)
        arrival = projection.to_px(50.0 + 10000 / METRES_PER_DEGREE_LAT, 8.0)
        assert symbol_share(image, *stop, COLORS[MarkerKind.FUEL]) > 0.2
        assert symbol_share(image, *stop, COLORS[MarkerKind.STOP], tolerance=8) < 0.02
        assert symbol_share(image, *arrival, COLORS[MarkerKind.PITCH]) > 0.2
