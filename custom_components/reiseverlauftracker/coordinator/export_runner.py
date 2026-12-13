"""Run an export of recorded trip data into its own folder below the media directory."""

import asyncio
from dataclasses import replace
from datetime import datetime
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from custom_components.reiseverlauftracker.const import TITLE_FORMAT_DATE
from custom_components.reiseverlauftracker.export import (
    FILE_SUFFIXES,
    BaseMapRef,
    ExportFile,
    ExportOptions,
    LogbookFigures,
    MapMarker,
    StepSeries,
    Stop,
    TrackPoint,
    export_trip,
    refresh_export,
)
from custom_components.reiseverlauftracker.export.texts import texts_for
from homeassistant.util import dt as dt_util

from .exports import ExportInfo, existing_files, remove_files, write_metadata
from .places import async_camp_site_name, async_place_name, user_agent
from .title import trip_title
from .trip_log import TrackCounters

if TYPE_CHECKING:
    from custom_components.reiseverlauftracker.settings import ReiseverlaufSettings
    from homeassistant.core import HomeAssistant

MEDIA_SOURCE_DIR = "local"
NOMINATIM_INTERVAL_S = 1.1


def media_base(hass: HomeAssistant, settings: ReiseverlaufSettings) -> Path:
    """Return the absolute output folder inside the local media directory."""
    return Path(hass.config.media_dirs.get(MEDIA_SOURCE_DIR, hass.config.path("media"))) / settings.output_dir


def media_url(settings: ReiseverlaufSettings, folder: str, name: str) -> str:
    """Return the authenticated media URL of an export file, as the companion app expects it."""
    return f"/media/{MEDIA_SOURCE_DIR}/{settings.output_dir}/{folder}/{name}"


async def async_export(
    hass: HomeAssistant,
    settings: ReiseverlaufSettings,
    data: tuple[list[TrackPoint], StepSeries | None, StepSeries | None],
    start: datetime,
    end: datetime,
    *,
    version: str | None,
    raw: dict[str, Any] | None = None,
    title: str | None = None,
    automatic: bool = True,
    folder: str | None = None,
    stops: tuple[Stop, ...] = (),
    logbook: LogbookFigures | None = None,
    counter_start: TrackCounters | None = None,
    markers: tuple[MapMarker, ...] = (),
    covered_trip: datetime | None = None,
) -> ExportInfo:
    """
    Export one trip; an earlier export in the same folder is replaced.

    Without `title`, the title follows the configured format and place names.
    Without `folder`, the folder is named after the local start time.
    `markers` are the map symbols besides start and end; whether the arrival is on a
    camp site is looked up here (docs/features/feat-12-kartensymbole.md 5.7).

    Raises:
        NotEnoughPointsError: Fewer than two usable positions.
        NoMovementError: The vehicle never left the minimum movement radius.
        OSError: The output folder cannot be written.

    """
    positions = data[0]
    tz = dt_util.get_default_time_zone()
    agent = user_agent(version)
    if title is None:
        start_place, end_place = await _async_places(hass, settings, positions)
        texts = texts_for(hass.config.language)
        title = trip_title(settings.title_format, texts, start, end, tz, start_place, end_place)
    arrival_stay = await async_arrival_stay(hass, settings, positions)
    options = replace(
        options_for(hass, settings, title, agent, stops, logbook), markers=markers, arrival_stay=arrival_stay
    )
    folder = folder or f"{start.astimezone(tz):%Y-%m-%d_%H%M}"
    return await hass.async_add_executor_job(
        _export_sync,
        media_base(hass, settings),
        folder,
        data,
        options,
        raw,
        start,
        end,
        automatic,
        counter_start,
        covered_trip,
    )


def options_for(
    hass: HomeAssistant,
    settings: ReiseverlaufSettings,
    title: str,
    agent: str,
    stops: tuple[Stop, ...],
    logbook: LogbookFigures | None,
) -> ExportOptions:
    """Return the options of an export run, taken from the settings and the instance."""
    return ExportOptions(
        title=title,
        scale=settings.scale,
        margin=settings.margin,
        language=hass.config.language,
        timezone=dt_util.get_default_time_zone(),
        standstill_kmh=settings.standstill_kmh,
        max_accuracy_m=settings.max_accuracy_m,
        min_point_distance_m=settings.min_point_distance_m,
        min_movement_m=settings.min_movement_m,
        elevation_hysteresis_m=settings.elevation_hysteresis_m,
        user_agent=agent,
        stops=stops,
        logbook=logbook,
        currency=hass.config.currency,
    )


async def async_refresh(
    hass: HomeAssistant,
    settings: ReiseverlaufSettings,
    info: ExportInfo,
    data: tuple[list[TrackPoint], StepSeries | None, StepSeries | None] | None,
    logbook: LogbookFigures | None,
    markers: tuple[MapMarker, ...] = (),
    *,
    redraw: bool = False,
    version: str | None = None,
) -> tuple[ExportInfo, bool]:
    """
    Renew statistics, map symbols, composite image and metadata of an export with new logbook figures.

    Without track `data` (no raw data left), only the metadata gets the new figures.
    The map symbols are drawn on the stored base map; without one, the map stays.
    With `redraw`, the map is drawn anew with tiles (docs/features/feat-12-kartensymbole.md 6.8).

    Returns:
        The renewed export, and whether its map was drawn anew with tiles.

    Raises:
        NotEnoughPointsError: Fewer than two usable positions.
        NoMovementError: The vehicle never left the minimum movement radius.
        OSError: The output folder cannot be written.

    """
    options = replace(
        options_for(hass, settings, info.title, user_agent(version), info.stops, logbook),
        markers=markers,
        arrival_stay=info.arrival_stay,
    )
    return await hass.async_add_executor_job(
        _refresh_sync, media_base(hass, settings), info, data, options, dt_util.utcnow(), redraw
    )


def _refresh_sync(
    base: Path,
    info: ExportInfo,
    data: tuple[list[TrackPoint], StepSeries | None, StepSeries | None] | None,
    options: ExportOptions,
    now: datetime,
    redraw: bool,
) -> tuple[ExportInfo, bool]:
    refreshed = replace(info, logbook=options.logbook, stops=options.stops, updated=now)
    redrawn = False
    if data is not None:
        result = refresh_export(
            *data, base / info.folder, options, existing_files(base, info), info.base_map, redraw=redraw
        )
        redrawn = result.map_redrawn
        refreshed = replace(
            refreshed,
            stats_text=result.stats_text,
            distance_km=result.stats.distance_km,
            driving_time=result.stats.moving_time,
            ferry_km=result.stats.ferry_km,
            ferry_time=result.stats.ferry_time,
            files={**info.files, **result.files},
            base_map=result.base_map,
        )
    write_metadata(base, refreshed)
    return refreshed, redrawn


def event_data(settings: ReiseverlaufSettings, info: ExportInfo, base: Path) -> dict[str, Any]:
    """Return the payload of the "ended" and "exported" events."""
    composite = info.files.get(ExportFile.COMPOSITE)
    return {
        "titel": info.title,
        "start": info.start.isoformat(),
        "ende": info.end.isoformat(),
        "abfahrt": (info.departure or info.start).isoformat(),
        "ankunft": (info.arrival or info.end).isoformat(),
        "strecke_km": round(info.distance_km, 1),
        "fahrzeit_min": round(info.driving_time.total_seconds() / 60),
        "ordner": info.folder,
        "dateien": [
            {"typ": kind.value, "name": name, "url": media_url(settings, info.folder, name)}
            for kind, name in info.files.items()
        ],
        "statistik": info.stats_text,
        "gesamtbild": str(base / info.folder / composite) if composite else None,
        "gesamtbild_url": media_url(settings, info.folder, composite) if composite else None,
        "faehre_km": round(info.ferry_km, 1),
        "faehre_min": round(info.ferry_time.total_seconds() / 60),
        "halte": [stop_data(s.place, s.start, s.end, ferry=s.ferry) for s in info.stops],
        "fahrtenbuch": info.logbook.as_dict() if info.logbook else None,
    }


def stop_data(place: str | None, start: datetime, end: datetime | None, *, ferry: bool = False) -> dict[str, Any]:
    """Return one stop as it appears in events and attributes; `faehre` marks a ferry crossing."""
    return {
        "ort": place,
        "von": start.isoformat(),
        "bis": end.isoformat() if end else None,
        "dauer_min": round(((end or dt_util.utcnow()) - start).total_seconds() / 60),
        "faehre": ferry,
    }


async def async_arrival_stay(
    hass: HomeAssistant, settings: ReiseverlaufSettings, positions: list[TrackPoint]
) -> str | None:
    """Return the camp site or pitch at the last usable position, or None."""
    usable = [p for p in positions if p.accuracy is None or p.accuracy <= settings.max_accuracy_m]
    if not settings.place_names or not usable:
        return None
    # Keep Nominatim's limit of one request a second after the title's place names.
    await asyncio.sleep(NOMINATIM_INTERVAL_S)
    last = max(usable, key=lambda p: p.time)
    return await async_camp_site_name(hass, settings, last.lat, last.lon)


async def _async_places(
    hass: HomeAssistant,
    settings: ReiseverlaufSettings,
    positions: list[TrackPoint],
) -> tuple[str | None, str | None]:
    usable = [p for p in positions if p.accuracy is None or p.accuracy <= settings.max_accuracy_m]
    if settings.title_format == TITLE_FORMAT_DATE or not usable:
        return None, None
    first, last = usable[0], usable[-1]
    start_place = await async_place_name(hass, settings, first.lat, first.lon)
    await asyncio.sleep(NOMINATIM_INTERVAL_S)
    end_place = await async_place_name(hass, settings, last.lat, last.lon)
    return start_place, end_place


def _export_sync(
    base: Path,
    folder: str,
    data: tuple[list[TrackPoint], StepSeries | None, StepSeries | None],
    options: ExportOptions,
    raw: dict[str, Any] | None,
    start: datetime,
    end: datetime,
    automatic: bool,
    counter_start: TrackCounters | None,
    covered_trip: datetime | None = None,
) -> ExportInfo:
    remove_files(base, folder, set(ExportFile))
    path = base / folder
    result = export_trip(*data, path, options)
    files = {kind: file.name for kind, file in result.files.items()}
    if raw is not None:
        raw_name = f"{result.basename}{FILE_SUFFIXES[ExportFile.RAW]}"
        (path / raw_name).write_text(json.dumps(raw), encoding="utf-8")
        files[ExportFile.RAW] = raw_name
    info = ExportInfo(
        folder=folder,
        title=result.title,
        start=start,
        end=end,
        distance_km=result.stats.distance_km,
        driving_time=result.stats.moving_time,
        files=files,
        stats_text=result.stats_text,
        automatic=automatic,
        departure=result.stats.departure,
        arrival=result.stats.arrival,
        stops=options.stops,
        logbook=options.logbook,
        counter_start=counter_start,
        covered_trip=covered_trip,
        base_map=(
            BaseMapRef(result.base_map.name, result.projection)
            if result.base_map is not None and result.projection is not None
            else None
        ),
        arrival_stay=options.arrival_stay,
        ferry_km=result.stats.ferry_km,
        ferry_time=result.stats.ferry_time,
    )
    write_metadata(base, info)
    return info
