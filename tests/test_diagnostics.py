"""Tests for the config entry diagnostics."""

from pytest_homeassistant.common import MockConfigEntry

from custom_components.reiseverlauftracker.diagnostics import async_get_config_entry_diagnostics
from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant

# Digits no timestamp or counter in the diagnostics can contain by chance; "50.0" once matched "21:54:50.003644".
LATITUDE = 50.123456
LONGITUDE = 8.654321


async def test_diagnostics_redact_positions(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    hass.states.async_set("sensor.camper_dplus", "ON")
    hass.states.async_set("device_tracker.camper_gps", "not_home", {"latitude": LATITUDE, "longitude": LONGITUDE})
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    result = await async_get_config_entry_diagnostics(hass, config_entry)

    assert result["trip"]["status"] == "unterwegs"
    assert result["trip"]["recorded_positions"] == 1
    assert result["detector"]["last_position"] == REDACTED
    assert result["detector"]["start_position"] == REDACTED
    assert str(LATITUDE) not in str(result)
    assert str(LONGITUDE) not in str(result)
    assert result["exports"] == []
