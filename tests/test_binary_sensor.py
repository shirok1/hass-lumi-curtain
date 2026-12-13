"""Charging status shared by HA battery automations and HomeKit Bridge."""

from homeassistant.helpers import entity_registry as er

from custom_components.lumi_curtain.const import DOMAIN

from .conftest import ADDRESS
from .test_integration import setup
from .test_sensor import sensor_ids


async def test_battery_charging(hass, entry, peripheral, ble):
    cover_id = await setup(hass, entry)
    registry = er.async_get(hass)
    cover = registry.async_get(cover_id)
    assert cover is not None
    charging_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{ADDRESS}_battery_charging"
    )
    assert charging_id is not None
    charging = registry.async_get(charging_id)
    assert charging is not None
    assert charging.device_id == cover.device_id
    assert charging.original_device_class == "battery_charging"
    assert charging.entity_category == "diagnostic"
    assert hass.states.get(charging_id).state == "off"

    enum_id = sensor_ids(hass, entry)["charging_state"]
    for code, expected, detail in (
        (1, "on", "charging"),
        (3, "off", "not_chargeable"),
        (2, "off", "not_charging"),
    ):
        peripheral.push(2, code, siid=5)
        await hass.async_block_till_done()
        assert hass.states.get(charging_id).state == expected
        assert hass.states.get(enum_id).state == detail
    ble[1].assert_awaited_once()

    await peripheral.disconnect()
    await hass.async_block_till_done()
    assert hass.states.get(charging_id).state == "unavailable"

    peripheral.properties.clear()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(cover_id).state == "open"
    assert hass.states.get(charging_id).state == "unavailable"
    peripheral.push(2, 1, siid=5)
    await hass.async_block_till_done()
    assert hass.states.get(charging_id).state == "on"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_only_charging_enabled_after_reload(hass, entry, ble):
    await setup(hass, entry)
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain != "binary_sensor":
            registry.async_update_entity(
                entity.entity_id, disabled_by=er.RegistryEntryDisabler.USER
            )
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    charging_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{ADDRESS}_battery_charging"
    )
    assert charging_id is not None
    assert hass.states.get(charging_id).state == "off"
    await hass.config_entries.async_unload(entry.entry_id)
