"""Local BLE control of Aqara HMCN02 curtains."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_platform_entity_service
from homeassistant.helpers.typing import ConfigType

from .const import BATTERY_CHARGING_KEY, CONF_LTMK, DEFAULT_NAME, DOMAIN
from .coordinator import CurtainCoordinator
from .spec import BUTTON_KEYS, EVENT_TYPES, SENSOR_PROPERTIES, SWITCH_PROPERTIES

type CurtainConfigEntry = ConfigEntry[CurtainCoordinator]
PLATFORMS = [
    Platform.COVER,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SWITCH,
    Platform.EVENT,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register native target selection for the curtain wake-up action."""
    async_register_platform_entity_service(
        hass,
        DOMAIN,
        "wake_up",
        entity_domain=Platform.COVER,
        schema={},
        func="async_wake_up",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CurtainConfigEntry) -> bool:
    """Authenticate and read state before adding the cover and sensors."""
    if entry.title == "Lumi Curtain":
        hass.config_entries.async_update_entry(entry, title=DEFAULT_NAME)
    coordinator = CurtainCoordinator(
        hass, entry.data["address"], entry.data[CONF_LTMK], entry
    )
    try:
        device = dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, entry.data["address"]), entry.entry_id
        )
        entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        expected_ids = {entry.unique_id} | {
            f"{entry.unique_id}_{key}"
            for key in (
                *SENSOR_PROPERTIES,
                BATTERY_CHARGING_KEY,
                *SWITCH_PROPERTIES,
                *BUTTON_KEYS,
                *EVENT_TYPES,
            )
        }
        disabled_ids = {entity.unique_id for entity in entities if entity.disabled_by}
        if (device and device.disabled_by) or (expected_ids <= disabled_ids):
            coordinator.data = {}
            await coordinator.async_shutdown()
        else:
            await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await coordinator.async_shutdown()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CurtainConfigEntry) -> bool:
    """Release the active connection after the entities unload."""
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_shutdown()
        return True
    return False
