"""Coordinator that feeds sensor changes into trip detection and records the trip."""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from custom_components.reiseverlauftracker.const import (
    DOMAIN,
    EVENT_TRIP_ENDED,
    EVENT_TRIP_EXPORTED,
    EVENT_TRIP_STARTED,
    EXPORT_CHOICE_ALL,
    LOGGER,
    OPEN_TOLL_PERIOD,
)
from custom_components.reiseverlauftracker.export import (
    ExportFile,
    LogbookFigures,
    MapMarker,
    NoMovementError,
    NotEnoughPointsError,
    StepSeries,
    Stop,
    TrackPoint,
)
from custom_components.reiseverlauftracker.utils.geo import Position
from homeassistant.const import ATTR_GPS_ACCURACY, ATTR_LATITUDE, ATTR_LONGITUDE, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.loader import async_get_loaded_integration
from homeassistant.util import dt as dt_util

from . import export_runner
from .cost_form import TravelCostForm
from .country_finder import CountryFinder
from .download_links import RENEW_INTERVAL, DownloadLinks
from .edit_form import EntryEditForm
from .export_refresher import ExportRefresher
from .export_runner import async_export, event_data, media_base
from .exports import ExportInfo, list_exports, read_raw, remove_files, set_countries
from .ferries import Ferries
from .late_form import LateEntryForm
from .logbook import LogbookEntry, Occasion
from .logbook_keeper import EntryContext, LogbookKeeper
from .manual_export import ManualContent, covered_trip, marker_entries, period_figures, period_stops
from .map_symbols import trip_markers
from .models import TripSnapshot
from .places import async_place_name
from .snapshot import ExportState, build_snapshot
from .tour_form import TourForm
from .tours import Tours
from .trip_detector import (
    DetectorSettings,
    TripClosed,
    TripDetector,
    TripDiscarded,
    TripEnded,
    TripEvent,
    TripPhase,
    TripResumed,
    TripStarted,
)
from .trip_log import RunningStatsSettings, TrackCounters, TripLog, TripStop

if TYPE_CHECKING:
    from custom_components.reiseverlauftracker.data import ReiseverlaufConfigEntry
    from custom_components.reiseverlauftracker.settings import ReiseverlaufSettings

STORAGE_VERSION = 1
DETECTOR_SAVE_DELAY_S = 10
LOG_SAVE_DELAY_S = 60
INVALID_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN}
REFRESH_INTERVAL = timedelta(minutes=1)


class ReiseverlaufDataUpdateCoordinator(DataUpdateCoordinator[TripSnapshot]):
    """Push-driven: state changes and deadlines update the snapshot, nothing is polled."""

    config_entry: ReiseverlaufConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ReiseverlaufConfigEntry, settings: ReiseverlaufSettings) -> None:
        """Create the coordinator; `async_start()` loads the stored state and subscribes."""
        super().__init__(hass, LOGGER, config_entry=entry, name=DOMAIN, update_interval=None)
        self.settings = settings
        self.detector = TripDetector(_detector_settings(settings))
        self.log: TripLog | None = None
        self.logbook = LogbookKeeper(
            hass,
            entry.entry_id,
            settings.tank_litres,
            media_base(hass, settings),
            on_change=self._publish,
            trip_titles=self.trip_titles,
            on_trip_changed=lambda start: self.refresher.schedule(start),
            on_changed_at=lambda moment: self.tours.schedule(moment),
        )
        self._detector_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.detector"
        )
        self._log_store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.trip_log")
        self._unsub_deadline: Callable[[], None] | None = None
        self._unsub_states: Callable[[], None] | None = None
        self._unsub_refresh: Callable[[], None] | None = None
        self._unsub_stop_check: Callable[[], None] | None = None
        self._unsub_links: Callable[[], None] | None = None
        self.download_links = DownloadLinks(hass, entry.entry_id)
        self._export_lock = asyncio.Lock()
        self._exporting = False
        self._export_failed = False
        self.last_export: ExportInfo | None = None
        self.exports: tuple[ExportInfo, ...] = ()
        self.export_choice: str | None = None
        self.late_form = LateEntryForm(self)
        self.edit_form = EntryEditForm(self)
        self.countries = CountryFinder(self)
        self.cost_form = TravelCostForm(self)
        self.refresher = ExportRefresher(self)
        self.ferries = Ferries(self)
        self.tours = Tours(self)
        self.tour_form = TourForm(self)

    async def async_start(self) -> None:
        """Restore detector, trip log and logbook, reconcile with the current D+ state and subscribe."""
        await self.logbook.async_load()
        self.logbook.prune_stops(dt_util.utcnow())
        if (stored := await self._detector_store.async_load()) is not None:
            try:
                self.detector = TripDetector(self.detector.settings, stored)
            except KeyError, ValueError:
                LOGGER.warning("Stored trip detection state is unreadable, starting fresh")
        if self.detector.phase is not TripPhase.IDLE and (stored_log := await self._log_store.async_load()):
            try:
                self.log = TripLog.from_dict(stored_log, self.log_settings())
            except KeyError, ValueError, TypeError:
                LOGGER.warning("Stored trip points are unreadable, recording continues without them")
        if self.log is not None:
            self.logbook.set_running_trip(self.log.distance_m, self.log.ascent_m, self.log.descent_m)
        elif self.logbook.logbook.running_trip_m:
            self.logbook.close_trip()

        await self._async_load_exports()
        self.last_export = next((info for info in self.exports if info.automatic), None)

        now = dt_util.utcnow()
        dplus = self.hass.states.get(self.settings.dplus_entity)
        if dplus is not None and dplus.state not in INVALID_STATES:
            events = self.detector.restore(self.settings.is_dplus_on(dplus.state), dplus.last_changed, now)
        else:
            events = self.detector.tick(now)
        self._handle(events)
        if (tracker := self.hass.states.get(self.settings.tracker_entity)) is not None:
            self._on_position(tracker, record=False)

        entities = [self.settings.dplus_entity, self.settings.tracker_entity, self.settings.speed_entity]
        if self.settings.altitude_entity:
            entities.append(self.settings.altitude_entity)
        self._unsub_states = async_track_state_change_event(self.hass, entities, self._on_state_change)
        self._unsub_refresh = async_track_time_interval(self.hass, self._on_refresh, REFRESH_INTERVAL)
        self._unsub_links = async_track_time_interval(self.hass, self._on_renew_links, RENEW_INTERVAL)
        self._schedule_stop_check()
        # The open toll sensor needs the countries of the trips of the last 12 months.
        self.countries.ensure_recent(now - OPEN_TOLL_PERIOD)
        self._publish()

    async def async_stop(self) -> None:
        """Unsubscribe and write pending state immediately."""
        for unsub in (
            self._unsub_states,
            self._unsub_deadline,
            self._unsub_refresh,
            self._unsub_stop_check,
            self._unsub_links,
        ):
            if unsub is not None:
                unsub()
        self._unsub_states = self._unsub_deadline = self._unsub_refresh = self._unsub_stop_check = None
        self._unsub_links = None
        self.refresher.cancel()
        self.tours.cancel()
        await self._detector_store.async_save(self.detector.as_dict())
        if self.log is not None:
            await self._log_store.async_save(self.log.as_dict())
        await self.logbook.async_save_now()

    async def async_refresh_exports(self) -> None:
        """Re-read the export folders, for example after files were deleted."""
        await self._async_load_exports()
        if self.last_export is not None:
            self.last_export = next((i for i in self.exports if i.folder == self.last_export.folder), None)
        self._publish()

    async def async_export_period(
        self,
        data: tuple[list[TrackPoint], StepSeries | None, StepSeries | None],
        start: datetime,
        end: datetime,
        settings: ReiseverlaufSettings,
        title: str | None,
    ) -> dict[str, Any]:
        """
        Export any period on request, announce it and return the event payload.

        The folder name holds start and end, so a manual export never replaces an automatic one.

        Raises:
            NotEnoughPointsError: Fewer than two usable positions.
            NoMovementError: The vehicle never left the minimum movement radius.

        """
        tz = dt_util.get_default_time_zone()
        local_start, local_end = start.astimezone(tz), end.astimezone(tz)
        end_format = "%H%M" if local_start.date() == local_end.date() else "%Y-%m-%d_%H%M"
        folder = f"{local_start:%Y-%m-%d_%H%M}-{local_end.strftime(end_format)}"
        content = await self._async_manual_content(start, end)
        covered = content.trip.start if content.trip is not None else None
        async with self._export_lock:
            info = await async_export(
                self.hass,
                settings,
                data,
                start,
                end,
                version=async_get_loaded_integration(self.hass, DOMAIN).version,
                raw=TripLog.from_export_inputs(start, data, self.log_settings()).as_dict(),
                title=title,
                automatic=False,
                folder=folder,
                stops=content.stops,
                logbook=content.logbook,
                markers=trip_markers(content.stops, marker_entries(self.logbook.logbook, start, end, covered), data[0]),
                covered_trip=covered,
            )
        await self._async_load_exports()
        self._publish()
        payload = event_data(self.settings, info, media_base(self.hass, self.settings))
        self.hass.bus.async_fire(EVENT_TRIP_EXPORTED, {"entry_id": self.config_entry.entry_id, **payload})
        return payload

    async def _async_manual_content(self, start: datetime, end: datetime) -> ManualContent:
        """
        Return stops and logbook figures of a manual export (docs/features/feat-03-export.md 5.7).

        A period holding one recognised trip takes those of its automatic export; any other period those within it.
        """
        if (trip := covered_trip(self.exports, start, end, self.active_trip_start)) is not None:
            return ManualContent(stops=trip.stops, logbook=trip.logbook, trip=trip)
        book = self.logbook.logbook
        stops = period_stops(book, self.exports, start, end, self.settings.min_stop_duration)
        if not book.entries and not book.travel_costs:
            return ManualContent(stops=stops)
        counter_start, counter_end = await self.late_form.async_counters_at(start, end)
        return ManualContent(
            stops=stops,
            logbook=period_figures(
                book,
                start,
                end,
                dt_util.get_default_time_zone(),
                counter_start_m=counter_start.distance_m,
                counter_end_m=counter_end.distance_m,
            ),
        )

    @property
    def active_trip_start(self) -> datetime | None:
        """Return the start of the trip that is still active; one that ended but may be resumed is not."""
        return self.log.start if self.log is not None and self.detector.phase is TripPhase.ACTIVE else None

    def trip_titles(self) -> dict[datetime, str]:
        """Return the titles of the exported trips by their start time."""
        return {info.start: info.title for info in self.exports if info.automatic and not info.is_tour}

    def export_label(self, info: ExportInfo) -> str:
        """Return the name of `info` in the export selection, in the time zone and language of the instance."""
        return info.label(dt_util.get_default_time_zone(), self.hass.config.language)

    def export_choice_options(self) -> list[str]:
        """Return the labels of all exports, newest first, and the "all" choice at the end."""
        return [*(self.export_label(info) for info in self.exports), EXPORT_CHOICE_ALL]

    def current_export_choice(self) -> str | None:
        """
        Return the chosen export, or the newest one if the choice is gone.

        It never falls back to "all" on its own, so a dashboard button cannot delete everything by accident.
        """
        options = self.export_choice_options()
        if self.export_choice in options:
            return self.export_choice
        return options[0] if len(options) > 1 else None

    def find_exports(self, choice: str) -> list[ExportInfo]:
        """Return the exports a selection label, a folder name or "all" refers to."""
        if choice == EXPORT_CHOICE_ALL:
            return list(self.exports)
        return [info for info in self.exports if choice in {info.folder, self.export_label(info)}]

    async def async_remove_files(self, exports: list[ExportInfo], kinds: set[ExportFile]) -> None:
        """Delete the given file kinds of the given exports and refresh the list."""
        base = media_base(self.hass, self.settings)
        for info in exports:
            await self.hass.async_add_executor_job(remove_files, base, info.folder, kinds)
        await self.async_refresh_exports()

    async def _async_load_exports(self) -> None:
        exports = await self.hass.async_add_executor_job(list_exports, media_base(self.hass, self.settings))
        self.exports = tuple(exports)

    async def async_raw_log(self, info: ExportInfo) -> TripLog | None:
        """Return the track of an export from its raw data, or None without readable raw data."""
        raw = await self.hass.async_add_executor_job(read_raw, media_base(self.hass, self.settings), info)
        if raw is None:
            return None
        try:
            return TripLog.from_dict(raw, self.log_settings())
        except KeyError, ValueError, TypeError:
            LOGGER.warning("Raw data of the export %s is unreadable", info.folder)
            return None

    async def async_store_countries(self, folder: str, countries: tuple[str, ...]) -> None:
        """Store the countries of an export in its metadata, never while an export writes it."""
        base = media_base(self.hass, self.settings)
        async with self._export_lock:
            info = await self.hass.async_add_executor_job(set_countries, base, folder, countries)
        if info is not None:
            self.replace_export(info)

    @property
    def export_lock(self) -> asyncio.Lock:
        """Return the lock held while an export writes its folder."""
        return self._export_lock

    def replace_export(self, info: ExportInfo) -> None:
        """Take over the changed metadata of one export, for the list and the last trip."""
        self.exports = tuple(info if i.folder == info.folder else i for i in self.exports)
        if self.last_export is not None and self.last_export.folder == info.folder:
            self.last_export = info
        self._publish()

    async def async_logbook_context(self) -> EntryContext:
        """Return trip and position for a manual logbook entry; the place is looked up like a stop's."""
        lat = lon = None
        if (tracker := self.hass.states.get(self.settings.tracker_entity)) is not None:
            lat, lon = _float(tracker.attributes.get(ATTR_LATITUDE)), _float(tracker.attributes.get(ATTR_LONGITUDE))
        place = await async_place_name(self.hass, self.settings, lat, lon) if lat is not None else None
        return EntryContext(trip_start=self.active_trip_start, lat=lat, lon=lon, place=place)

    async def async_save_logbook_form(self) -> LogbookEntry:
        """
        Save the logbook form as an entry.

        Returns:
            The new entry.

        """
        if self.logbook.late is not None:
            return await self.late_form.async_save()
        context = EntryContext() if self.logbook.pending else await self.async_logbook_context()
        return await self.logbook.async_save_draft(context)

    @callback
    def async_start_trip(self) -> None:
        """Start a trip, or resume the ended one, without D+."""
        self._handle(self.detector.start_manually(dt_util.utcnow()))
        self._publish()

    @callback
    def async_end_trip(self) -> None:
        """End the running trip now."""
        self._handle(self.detector.end_manually(dt_util.utcnow()))
        self._publish()

    async def _async_update_data(self) -> TripSnapshot:
        """Return the current snapshot; only used by a manual refresh."""
        return self._snapshot()

    @callback
    def _on_state_change(self, event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        if state is None or state.state in INVALID_STATES:
            return
        entity_id = event.data["entity_id"]
        if entity_id == self.settings.dplus_entity:
            dplus_on = self.settings.is_dplus_on(state.state)
            self._handle(self.detector.update_dplus(dplus_on, state.last_changed))
            self._on_dplus_for_stops(dplus_on, state.last_changed)
        elif entity_id == self.settings.tracker_entity:
            self._on_position(state)
        elif (value := _float(state.state)) is not None and self.log is not None:
            if entity_id == self.settings.speed_entity:
                self.log.add_speed(state.last_updated, value)
            else:
                self.log.add_altitude(state.last_updated, value)
                self.logbook.set_running_trip(self.log.distance_m, self.log.ascent_m, self.log.descent_m)
            self._save_log()
            return
        else:
            return
        self._publish()

    def _on_position(self, state: State, *, record: bool = True) -> None:
        lat, lon = _float(state.attributes.get(ATTR_LATITUDE)), _float(state.attributes.get(ATTR_LONGITUDE))
        if lat is None or lon is None:
            return
        accuracy = _float(state.attributes.get(ATTR_GPS_ACCURACY))
        at = state.last_updated
        if accuracy is None or accuracy <= self.settings.max_accuracy_m:
            self._handle(self.detector.update_position(Position(lat, lon), at))
        if record and self.log is not None:
            self.log.add_position(at, lat, lon, accuracy)
            self.logbook.set_running_trip(self.log.distance_m, self.log.ascent_m, self.log.descent_m)
            self._save_log()

    def _on_dplus_for_stops(self, dplus_on: bool, at: datetime) -> None:
        if self.log is None:
            return
        if not dplus_on:
            self.log.begin_stop(at)
            self._schedule_stop_check()
        elif (stop := self.log.end_stop(at, self.settings.min_stop_duration)) is not None:
            if stop.place is None:
                self._lookup_stop_place(stop.start, stop.lat, stop.lon)
            self.ferries.check(stop)
        if self.log.stops:
            self._remember_stop(self.log.stops[-1])
        self._save_log()

    def _remember_stop(self, stop: TripStop) -> None:
        """Keep the stop, also a short one, in the logbook for late entries (feat-09 6.1)."""
        if self.log is not None:
            self.logbook.record_stop(self.log.start, stop.start, stop.end, lat=stop.lat, lon=stop.lon, place=stop.place)

    def _schedule_stop_check(self) -> None:
        if self._unsub_stop_check is not None:
            self._unsub_stop_check()
            self._unsub_stop_check = None
        stop = self.log.open_stop if self.log is not None else None
        if stop is None or stop.place is not None:
            return
        remaining = stop.start + self.settings.min_stop_duration - dt_util.utcnow()
        self._unsub_stop_check = async_call_later(self.hass, max(remaining.total_seconds(), 0), self._on_stop_check)

    @callback
    def _on_stop_check(self, _now: datetime) -> None:
        self._unsub_stop_check = None
        stop = self.log.open_stop if self.log is not None else None
        if stop is not None and stop.place is None:
            self._lookup_stop_place(stop.start, stop.lat, stop.lon)
        self._publish()

    def _lookup_stop_place(self, start: datetime, lat: float | None, lon: float | None) -> None:
        """Look up the place of a stop that reached the minimum duration, then announce it to the logbook."""

        async def lookup() -> None:
            place = await async_place_name(self.hass, self.settings, lat, lon)
            if self.log is None:
                return
            if place is not None:
                self.log.set_stop_place(start, place)
                self.logbook.set_stop_place(start, place)
                self._save_log()
                self._publish()
            self.logbook.announce(
                Occasion.STOP,
                dt_util.utcnow(),
                trip_start=self.log.start,
                stop_start=start,
                lat=lat,
                lon=lon,
                place=place,
            )

        self.config_entry.async_create_task(self.hass, lookup(), "reiseverlauftracker stop place")

    @callback
    def _on_refresh(self, _now: datetime) -> None:
        if self.detector.phase is TripPhase.ACTIVE:
            self._publish()

    @callback
    def _on_renew_links(self, _now: datetime) -> None:
        self.download_links.renew()
        self.async_update_listeners()

    @callback
    def _on_deadline(self, now: datetime) -> None:
        self._unsub_deadline = None
        self._handle(self.detector.tick(now))
        self._publish()

    def _handle(self, events: list[TripEvent]) -> None:
        for trip_event in events:
            LOGGER.debug("Trip event: %s", trip_event)
            match trip_event:
                case TripStarted(start=start):
                    self._export_failed = False
                    self._begin_log(start)
                    self.config_entry.async_create_task(
                        self.hass, self._async_announce_start(start), "reiseverlauftracker start place"
                    )
                case TripResumed(start=start):
                    self._export_failed = False
                    if self.log is None:
                        self._begin_log(start)
                    self._fire_started(start, resumed=True)
                case TripEnded():
                    self._on_trip_ended(trip_event)
                case TripDiscarded() | TripClosed():
                    self._drop_log()
        self._detector_store.async_delay_save(self.detector.as_dict, DETECTOR_SAVE_DELAY_S)
        self._schedule_deadline()

    def _on_trip_ended(self, trip_event: TripEnded) -> None:
        LOGGER.info("Trip from %s to %s ended", trip_event.start, trip_event.end)
        if self.log is None:
            LOGGER.warning("No points were recorded for the trip that started at %s", trip_event.start)
            self._export_failed = True
            return
        positions, speed, altitude = self.log.export_inputs()
        data = ([p for p in positions if p.time <= trip_event.end], speed, altitude)
        stops = self.log.export_stops(trip_event.end, self.settings.min_stop_duration)
        logbook = self.logbook.trip_figures(trip_event.start)
        markers = trip_markers(stops, self.logbook.logbook.trip_entries(trip_event.start), data[0])
        self._exporting = True
        self.config_entry.async_create_task(
            self.hass,
            self._async_export_ended(
                trip_event, data, self.log.as_dict(), stops, logbook, self.log.counter_start, markers
            ),
            "reiseverlauftracker export",
        )

    async def _async_export_ended(
        self,
        trip_event: TripEnded,
        data: Any,
        raw: dict[str, Any],
        stops: tuple[Stop, ...],
        logbook: LogbookFigures | None,
        counter_start: TrackCounters | None,
        markers: tuple[MapMarker, ...] = (),
    ) -> None:
        async with self._export_lock:
            try:
                info = await async_export(
                    self.hass,
                    self.settings,
                    data,
                    trip_event.start,
                    trip_event.end,
                    version=async_get_loaded_integration(self.hass, DOMAIN).version,
                    raw=raw,
                    stops=stops,
                    logbook=logbook,
                    counter_start=counter_start,
                    markers=markers,
                )
            except NotEnoughPointsError, NoMovementError:
                LOGGER.warning("Trip from %s has no usable movement to export", trip_event.start)
                self._export_failed = True
            except Exception:  # noqa: BLE001 - A failed export must not leave the status stuck.
                LOGGER.exception("Export of the trip from %s failed", trip_event.start)
                self._export_failed = True
            else:
                self.last_export = info
                self._export_failed = False
                await self._async_load_exports()
                payload = event_data(self.settings, info, media_base(self.hass, self.settings))
                self.hass.bus.async_fire(
                    EVENT_TRIP_ENDED,
                    {"entry_id": self.config_entry.entry_id, "fortgesetzt": trip_event.resumed, **payload},
                )
            finally:
                self._exporting = False
                self._publish()
        if self.settings.place_names:
            info = self.last_export if self.last_export and self.last_export.start == trip_event.start else None
            if info is not None:
                self.countries.expect(info.folder)
            self.config_entry.async_create_background_task(
                self.hass, self._async_after_export(trip_event.start, info, raw), "reiseverlauftracker trip places"
            )

    async def _async_after_export(self, trip_start: datetime, info: ExportInfo | None, raw: dict[str, Any]) -> None:
        """Name the trip's stops, then find its countries; one after the other, so Nominatim sees one request a second."""
        await self._async_name_stops(trip_start)
        if info is not None:
            await asyncio.sleep(export_runner.NOMINATIM_INTERVAL_S)
            await self.countries.async_find(info.folder, TripLog.from_dict(raw, self.log_settings()))

    async def _async_name_stops(self, trip_start: datetime) -> None:
        """Look up the places of the trip's stops that have none yet, mostly short ones, one per second."""
        for stop in self.logbook.logbook.stops_of_trip(trip_start):
            if stop.place is not None or stop.lat is None:
                continue
            await asyncio.sleep(export_runner.NOMINATIM_INTERVAL_S)
            if (place := await async_place_name(self.hass, self.settings, stop.lat, stop.lon)) is None:
                continue
            self.logbook.set_stop_place(stop.start, place)
            if self.log is not None and self.log.start == trip_start:
                self.log.set_stop_place(stop.start, place)
                self._save_log()

    def _begin_log(self, start: datetime) -> None:
        self.log = TripLog(start, self.log_settings())
        book = self.logbook.logbook
        self.log.counter_start = TrackCounters(book.distance_counter_m, book.ascent_counter_m, book.descent_counter_m)
        if (tracker := self.hass.states.get(self.settings.tracker_entity)) is not None:
            lat, lon = _float(tracker.attributes.get(ATTR_LATITUDE)), _float(tracker.attributes.get(ATTR_LONGITUDE))
            if lat is not None and lon is not None:
                accuracy = _float(tracker.attributes.get(ATTR_GPS_ACCURACY))
                self.log.add_position(min(start, tracker.last_updated), lat, lon, accuracy)
        for entity_id, add in (
            (self.settings.speed_entity, self.log.add_speed),
            (self.settings.altitude_entity, self.log.add_altitude),
        ):
            if entity_id and (sensor := self.hass.states.get(entity_id)) is not None:
                if (value := _float(sensor.state)) is not None:
                    add(min(start, sensor.last_updated), value)
        self._save_log()

    def _drop_log(self) -> None:
        self.log = None
        self.logbook.close_trip()
        self.config_entry.async_create_task(self.hass, self._log_store.async_remove())

    def _save_log(self) -> None:
        if self.log is not None:
            self._log_store.async_delay_save(self.log.as_dict, LOG_SAVE_DELAY_S)

    def save_log(self) -> None:
        """Store the running trip's log soon, e.g. after one of its stops was marked as ferry."""
        self._save_log()

    def publish(self) -> None:
        """Tell the entities about a change, e.g. a stop marked as ferry."""
        self._publish()

    async def _async_announce_start(self, start: datetime) -> None:
        log = self.log
        first = log.positions[0] if log and log.positions else None
        place = await async_place_name(
            self.hass, self.settings, first.lat if first else None, first.lon if first else None
        )
        if log is not None and log is self.log:
            log.start_place = place
            self._save_log()
            self._publish()
        self._fire_started(start, resumed=False)
        if log is not None and log is self.log:
            self.logbook.announce(
                Occasion.TRIP_START,
                dt_util.utcnow(),
                trip_start=start,
                lat=first.lat if first else None,
                lon=first.lon if first else None,
                place=place,
            )

    def _fire_started(self, start: datetime, *, resumed: bool) -> None:
        self.hass.bus.async_fire(
            EVENT_TRIP_STARTED,
            {
                "entry_id": self.config_entry.entry_id,
                "start": start.isoformat(),
                "resumed": resumed,
                "startort": self.log.start_place if self.log else None,
            },
        )

    def _schedule_deadline(self) -> None:
        if self._unsub_deadline is not None:
            self._unsub_deadline()
            self._unsub_deadline = None
        if (deadline := self.detector.next_deadline()) is not None:
            self._unsub_deadline = async_track_point_in_utc_time(self.hass, self._on_deadline, deadline)

    def _publish(self) -> None:
        self.async_set_updated_data(self._snapshot())

    def _snapshot(self) -> TripSnapshot:
        exports = ExportState(self.last_export, self.exports, self._exporting, self._export_failed)
        return build_snapshot(self.detector, self.log, exports, dt_util.utcnow(), self.settings.min_stop_duration)

    def log_settings(self) -> RunningStatsSettings:
        """Return the thresholds of the trip log, taken from the settings."""
        return RunningStatsSettings(
            max_accuracy_m=self.settings.max_accuracy_m,
            standstill_kmh=self.settings.standstill_kmh,
            min_movement_m=self.settings.min_movement_m,
            elevation_hysteresis_m=self.settings.elevation_hysteresis_m,
        )


def _detector_settings(settings: ReiseverlaufSettings) -> DetectorSettings:
    return DetectorSettings(
        end_delay=settings.end_delay,
        merge_window=settings.merge_window,
        min_movement_m=settings.min_movement_m,
    )


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except TypeError, ValueError:
        return None
