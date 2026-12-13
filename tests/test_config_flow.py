"""Config flow tests authenticate against the simulated BLE peripheral."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType, UnknownFlow
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.translation import async_get_translations

from custom_components.lumi_curtain.const import DOMAIN
from custom_components.lumi_curtain.transport import Session

from .conftest import ADDRESS, LTMK


async def manual_init(hass, *, context, data=None):
    source = context["source"]
    if source == "user":
        result = await hass.config_entries.flow.async_init(DOMAIN, context=context)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "manual"}
        )
        if data is not None:
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], data
            )
        return result
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context=context, data=data
    )
    if result["type"] == FlowResultType.MENU:
        step = "bluetooth_manual" if source == "bluetooth" else "reauth_manual"
        return await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": step}
        )
    return result


@pytest.mark.parametrize("pending_discovery", [True, False])
async def test_user_setup(hass, peripheral, ble, pending_discovery):
    if pending_discovery:
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "bluetooth"}, data=discovery()
        )
    result = await manual_init(hass, context={"source": "user"})
    assert result["type"] == FlowResultType.FORM
    assert set(result["data_schema"].schema) == {"address", "ltmk"}
    with patch("custom_components.lumi_curtain.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                "address": ADDRESS.lower().replace(":", "-"),
                "ltmk": LTMK.hex().upper(),
            },
        )
        await hass.async_block_till_done()
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Aqara Curtain"
    assert result["data"] == {"address": ADDRESS, "ltmk": LTMK.hex()}
    assert result["result"].unique_id == ADDRESS
    peripheral.client.disconnect.assert_awaited_once()


@pytest.mark.parametrize(
    ("address", "ltmk", "failure", "errors"),
    [
        ("not-a-mac", LTMK.hex(), None, {"address": "invalid_address"}),
        (ADDRESS, "short", None, {"base": "invalid_ltmk"}),
        (ADDRESS, "g" * 64, None, {"base": "invalid_ltmk"}),
        (ADDRESS, LTMK.hex(), "auth", {"base": "invalid_auth"}),
        (ADDRESS, LTMK.hex(), "unreachable", {"base": "cannot_connect"}),
    ],
)
async def test_validation_errors(hass, peripheral, ble, address, ltmk, failure, errors):
    if failure == "auth":
        peripheral.reject = True
    if failure == "unreachable":
        ble[0].return_value = None
    result = await manual_init(
        hass, context={"source": "user"}, data={"address": address, "ltmk": ltmk}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == errors


async def test_duplicate(hass, entry, ble):
    entry.add_to_hass(hass)
    result = await manual_init(
        hass,
        context={"source": "user"},
        data={"address": ADDRESS, "ltmk": LTMK.hex()},
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    ble[1].assert_not_called()


async def test_reauthentication(hass, entry, peripheral, ble):
    entry.add_to_hass(hass)
    result = await manual_init(
        hass,
        context={"source": "reauth", "entry_id": entry.entry_id},
        data=entry.data,
    )
    assert result["step_id"] == "reauth_manual"
    progress = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]
    assert progress["context"]["title_placeholders"]["suffix"] == "DDEEFF"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ltmk": "bad"}
    )
    assert result["errors"] == {"base": "invalid_ltmk"}
    with patch.object(hass.config_entries, "async_reload", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"ltmk": LTMK.hex()}
        )
        await hass.async_block_till_done()
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"


def discovery(
    name="lumi.curtain.hmcn02", payload=None, connectable=True, source="proxy-1"
):
    from bleak.backends.device import BLEDevice
    from homeassistant.components.bluetooth import BluetoothServiceInfoBleak

    from custom_components.lumi_curtain.const import MIBEACON_UUID

    return BluetoothServiceInfoBleak(
        name=name,
        address=ADDRESS,
        rssi=-50,
        manufacturer_data={},
        service_data={MIBEACON_UUID: payload} if payload is not None else {},
        service_uuids=[],
        source=source,
        device=BLEDevice(ADDRESS, name, {"source": source}),
        advertisement=None,
        connectable=connectable,
        time=0,
        tx_power=None,
    )


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        ("lumi.curtain.hmcn02", None),
        ("Mijia mesh demo", bytes.fromhex("9053390c01ffeeddccbbaa")),
        ("", bytes.fromhex("9853390c01ffeeddccbbaa")),
        ("", bytes.fromhex("8053390c01")),
        (ADDRESS, bytes.fromhex("b054390c01ffeeddccbbaa080e00")),
    ],
)
async def test_bluetooth_discovery(hass, peripheral, ble, name, payload):
    result = await manual_init(
        hass,
        context={"source": "bluetooth"},
        data=discovery(name, payload),
    )
    assert result["step_id"] == "bluetooth_manual"
    assert result["description_placeholders"] is None
    assert set(result["data_schema"].schema) == {"ltmk"}
    ble[1].assert_not_called()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"ltmk": "invalid"},
    )
    assert result["step_id"] == "bluetooth_manual"
    assert result["errors"] == {"base": "invalid_ltmk"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"ltmk": LTMK.hex()},
    )
    await hass.async_block_till_done()
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["title"] == "Aqara Curtain"
    assert result["data"] == {"address": ADDRESS, "ltmk": LTMK.hex()}
    assert result["result"].unique_id == ADDRESS
    entry = result["result"]
    assert entry.state == ConfigEntryState.LOADED
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    # HA's completion page uses this registered device for naming and area selection.
    assert devices[0].name == "Aqara Curtain"
    assert devices[0].primary_config_entry == entry.entry_id
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("name", "payload", "connectable", "reason"),
    [
        ("lumi.curtain.hmcn02", None, False, "not_connectable"),
        ("Mijia mesh demo", None, True, "not_supported"),
        ("lumi.curtain.hmcn05", None, True, "not_supported"),
        ("Other device", bytes.fromhex("9053380c01"), True, "not_supported"),
        ("Other device", bytes.fromhex("9053390c"), True, "not_supported"),
        ("Other device", bytes.fromhex("9001390c01"), True, "not_supported"),
        # A name must not override a different product ID in the advertisement.
        ("lumi.curtain.hmcn02", bytes.fromhex("9053380c01"), True, "not_supported"),
        ("lumi.curtain.hmcn02", b"", True, "not_supported"),
        # An embedded MAC must identify the broadcaster, not another device.
        ("Mijia mesh demo", bytes.fromhex("9053390c01"), True, "not_supported"),
        (
            "Mijia mesh demo",
            bytes.fromhex("9053390c01060504030201"),
            True,
            "not_supported",
        ),
    ],
)
async def test_discovery_rejects_other_devices(
    hass, ble, name, payload, connectable, reason
):
    result = await manual_init(
        hass,
        context={"source": "bluetooth"},
        data=discovery(name, payload, connectable),
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == reason
    ble[1].assert_not_called()


async def test_discovery_deduplicates_proxy_sources(hass, entry, ble):
    first = await manual_init(
        hass,
        context={"source": "bluetooth"},
        data=discovery(source="proxy-1"),
    )
    second = await manual_init(
        hass,
        context={"source": "bluetooth"},
        data=discovery(source="proxy-2"),
    )
    assert first["type"] == FlowResultType.FORM
    assert second["type"] == FlowResultType.ABORT
    assert second["reason"] == "already_in_progress"
    hass.config_entries.flow.async_abort(first["flow_id"])
    entry.add_to_hass(hass)
    third = await manual_init(
        hass,
        context={"source": "bluetooth"},
        data=discovery(),
    )
    assert third["reason"] == "already_configured"
    ble[1].assert_not_called()


async def test_proxy_small_mtu_error(hass, peripheral, ble):
    from custom_components.lumi_curtain.transport import AUTH

    peripheral.characteristics[AUTH].max_write_without_response_size = 20
    result = await manual_init(
        hass,
        context={"source": "bluetooth"},
        data=discovery(),
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"ltmk": LTMK.hex()},
    )
    assert result["errors"] == {"base": "unsupported_mtu"}
    peripheral.client.disconnect.assert_awaited_once()


@pytest.mark.parametrize(
    ("language", "label", "flow_title"),
    [
        ("zh-Hans", "加密密钥 (LTMK)", "Aqara 窗帘 DDEEFF"),
        (
            "en",
            "Encryption key (LTMK)",
            "Aqara Curtain DDEEFF",
        ),
    ],
)
async def test_discovery_translations(hass, language, label, flow_title):
    result = await manual_init(hass, context={"source": "bluetooth"}, data=discovery())
    translations = await async_get_translations(hass, language, "config", {DOMAIN})
    prefix = f"component.{result['handler']}.config.step.{result['step_id']}"
    assert translations[f"{prefix}.data.ltmk"] == label
    assert f"{prefix}.title" not in translations
    assert "{address}" not in translations[f"{prefix}.description"]
    progress = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]
    assert (
        translations[f"component.{DOMAIN}.config.flow_title"].format(
            **progress["context"]["title_placeholders"]
        )
        == flow_title
    )


@pytest.mark.parametrize("source", ["user", "bluetooth", "reauth"])
async def test_failed_connection_retains_credentials(hass, entry, ble, source):
    ble[0].return_value = None
    context = {"source": source}
    if source == "reauth":
        entry.add_to_hass(hass)
        context["entry_id"] = entry.entry_id
    result = await manual_init(
        hass, context=context, data=discovery() if source == "bluetooth" else None
    )
    user_input = {"ltmk": LTMK.hex()}
    if source == "user":
        user_input["address"] = ADDRESS
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input
    )
    assert result["errors"] == {"base": "cannot_connect"}
    fields = {field.schema: field for field in result["data_schema"].schema}
    for key, value in user_input.items():
        assert fields[key].description["suggested_value"] == value
    assert result["data_schema"].schema[fields["ltmk"]].config["type"] == "password"


@pytest.mark.parametrize("language", ["en", "zh-Hans"])
async def test_discovery_menu_uses_device_title(hass, language):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "bluetooth"}, data=discovery()
    )
    translations = await async_get_translations(hass, language, "config", {DOMAIN})
    prefix = f"component.{DOMAIN}.config.step.bluetooth_confirm"
    assert f"{prefix}.title" not in translations
    assert "{address}" not in translations[f"{prefix}.description"]
    assert result["menu_options"] == ["cloud", "bluetooth_manual"]
    hass.config_entries.flow.async_abort(result["flow_id"])


@pytest.mark.parametrize("phase", ["login", "close"])
async def test_abort_during_reauth_keeps_saved_key(hass, entry, peripheral, ble, phase):
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, data={"address": ADDRESS, "ltmk": "11" * 32}
    )
    result = await manual_init(
        hass, context={"source": "reauth", "entry_id": entry.entry_id}, data=entry.data
    )
    started, release = asyncio.Event(), asyncio.Event()
    original = getattr(Session, phase)

    async def pause(session, *args):
        started.set()
        await release.wait()
        await original(session, *args)

    flow_id = result["flow_id"]
    with (
        patch.object(Session, phase, pause),
        patch.object(hass.config_entries, "async_schedule_reload") as reload,
    ):
        task = asyncio.create_task(
            hass.config_entries.flow.async_configure(flow_id, {"ltmk": LTMK.hex()})
        )
        await started.wait()
        hass.config_entries.flow.async_abort(flow_id)
        release.set()
        with pytest.raises(asyncio.CancelledError if phase == "login" else UnknownFlow):
            await task
        reload.assert_not_called()
    assert entry.data["ltmk"] == "11" * 32
    peripheral.client.disconnect.assert_awaited_once()


async def test_user_setup_leaves_active_bluetooth_flow_alone(hass, ble):
    active = await manual_init(hass, context={"source": "bluetooth"}, data=discovery())
    result = await manual_init(
        hass, context={"source": "user"}, data={"address": ADDRESS, "ltmk": LTMK.hex()}
    )
    assert result["reason"] == "already_in_progress"
    ble[1].assert_not_awaited()
    hass.config_entries.flow.async_abort(active["flow_id"])
