"""Battery charging status for Home Assistant and HomeKit Bridge."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CurtainConfigEntry
from .const import BATTERY_CHARGING_KEY
from .entity import CurtainEntity
from .spec import CHARGING_STATE


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CurtainConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Expose charging alongside the detailed three-state sensor."""
    async_add_entities([BatteryChargingSensor(entry)])


class BatteryChargingSensor(CurtainEntity, BinarySensorEntity):
    """Report whether the curtain is actively charging."""

    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: CurtainConfigEntry) -> None:
        super().__init__(entry, BATTERY_CHARGING_KEY)

    @property
    def available(self) -> bool:
        return super().available and CHARGING_STATE in self.coordinator.data

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.get(CHARGING_STATE) == 1
