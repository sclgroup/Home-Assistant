# MOES ZM-3P63M | Home Assistant ZHA | corrected community version by sclgroup
# v2.3 developed with OpenAI ChatGPT (Codex) assistance on segmented reports,
# Tuya datapoint mappings, AC frequency and L1-L3 sensor labels.
# Requirements, device logs and hardware testing by sclgroup.
# Original ZHA quirk by rosicenko:
# https://github.com/zigpy/zha-device-handlers/issues/5117#issuecomment-6196655057
# Distributed by HomeBrainz as moes_ts0601_3ph_meter.py:
# https://www.homebrainz.shop/en/p/moes-zm-3p63m-zigbee-three-phase-energy-meter-63a
# Segmented reports and additional DP mappings adapted from:
# https://github.com/Koenkk/zigbee-herdsman-converters/blob/master/src/devices/moes.ts
# https://github.com/Koenkk/zigbee2mqtt/issues/32948
# Upstream notice for the zigbee-herdsman-converters portions:
# MIT License
#
# Copyright (c) 2018 Koen Kanters
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""Moes 3-phase power meter (TS0601 _TZE284_cf4b5ktf) - ZHA quirk v2.3 (rate-limited diagnostics)."""

from zigpy import types as t
from zigpy.zcl.clusters.homeautomation import ElectricalMeasurement
from zigpy.zcl.clusters.smartenergy import Metering

from zhaquirks.tuya import DPToAttributeMapping, TuyaLocalCluster
from zhaquirks.tuya.builder import TuyaQuirkBuilder
import asyncio
from collections import deque
from datetime import datetime, timezone
from functools import lru_cache
from zhaquirks.tuya import TuyaData, TuyaDatapointData, TuyaDPType
from zhaquirks.tuya.mcu import TuyaMCUCluster
import time
import logging
from typing import Final

from zigpy.zcl import BaseCommandDefs, ClusterType, foundation
from zigpy.zcl.clusters.general import Ota
from zhaquirks.tuya import TuyaCommand
try:
    from zhaquirks.clusters import CustomCluster
    from zhaquirks.builder import EntityType, SensorDeviceClass, SensorStateClass
except ImportError:
    from zigpy.quirks import CustomCluster
    from zigpy.quirks.v2.homeassistant import EntityType
    from zigpy.quirks.v2.homeassistant.sensor import SensorDeviceClass, SensorStateClass

_LOG = logging.getLogger(__name__)

# Protocol reference: Koenkk/zigbee-herdsman-converters src/devices/moes.ts
# (moesMeterSegments, ZM7LT3), zigbee2mqtt issue 32948.
# Threshold edits and manual refresh requests are handled by the controls cluster.
_START = dict(seq=t.uint16_t, length=t.uint32_t, unk1=t.uint32_t,
              clusterid=t.uint16_t, unk2=t.uint8_t, cmd=t.uint8_t, unk3=t.uint16_t)
_PART = dict(zero=t.uint8_t, seq=t.uint16_t, position=t.uint32_t,
             msgpart=t.LVBytes, msgpartcrc=t.uint8_t)
_END = dict(seq=t.uint16_t, zero=t.uint16_t)


# v2.3: local controls and session diagnostics.
_LIMITS = {
    "over_current_limit": (1, 1, 63, "A", "Overcurrent threshold"),
    "over_voltage_limit": (3, 230, 300, "V", "Overvoltage threshold"),
    "under_voltage_limit": (4, 90, 190, "V", "Undervoltage threshold"),
}


def _offsets(raw):
    if not raw or len(raw) % 4 or len(raw) > 255:
        raise ValueError("Incomplete DP17 report")
    offsets = {}
    for record, low, high, _, _ in _LIMITS.values():
        hits = [i for i in range(0, len(raw), 4) if raw[i] == record]
        if len(hits) != 1:
            raise ValueError(f"Missing or duplicate DP17 record {record}")
        pos = hits[0] + 2
        if not low <= int.from_bytes(raw[pos:pos+2], "big") <= high:
            raise ValueError(f"Unexpected DP17 record {record}")
        offsets[record] = pos
    return offsets


def _patch_limit(raw, key, value):
    record, low, high, _, _ = _LIMITS[key]
    if int(value) != value or not low <= value <= high:
        raise ValueError(f"Expected whole number in {low}..{high}")
    pos = _offsets(raw)[record]
    return raw[:pos] + int(value).to_bytes(2, "big") + raw[pos+2:]


class MeterControls(TuyaLocalCluster):
    """Local only. Send only DP17 edits and DP44 refresh requests."""

    cluster_id = 0xFC43
    ep_attribute = "moes_controls"
    name = "MOES meter controls"

    class AttributeDefs(foundation.BaseAttributeDefs):
        over_current_limit: Final = foundation.ZCLAttributeDef(id=1, type=t.uint16_t, access="rw")
        over_voltage_limit: Final = foundation.ZCLAttributeDef(id=3, type=t.uint16_t, access="rw")
        under_voltage_limit: Final = foundation.ZCLAttributeDef(id=4, type=t.uint16_t, access="rw")
        refresh_meter: Final = foundation.ZCLAttributeDef(id=44, type=t.uint8_t, access="w")
        reports: Final = foundation.ZCLAttributeDef(id=100, type=t.uint32_t, access="r")
        interval: Final = foundation.ZCLAttributeDef(id=101, type=t.uint32_t, access="r")
        last_report: Final = foundation.ZCLAttributeDef(id=102, type=t.CharacterString, access="r")
        invalid_packets: Final = foundation.ZCLAttributeDef(id=103, type=t.uint32_t, access="r")
        checksum_errors: Final = foundation.ZCLAttributeDef(id=104, type=t.uint32_t, access="r")
        timeouts: Final = foundation.ZCLAttributeDef(id=105, type=t.uint32_t, access="r")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._settings = None
        self._edit_lock = asyncio.Lock()
        self._confirmation = None
        self._report_times = deque(maxlen=10)
        self._last_received_utc = None
        self._next_diagnostics = 0.0
        self._diagnostics_timer = None
        self._counts = dict(reports=0, invalid_packets=0, checksum_errors=0, timeouts=0)

    def count_event(self, key):
        self._counts[key] += 1
        self.update_attribute(key, self._counts[key])

    _DIAGNOSTIC_PERIOD = 60.0

    def measurement(self):
        """Count all reports, publishing the first immediately and coalescing bursts."""
        loop = asyncio.get_running_loop()
        now = loop.time()
        first = not self._report_times
        self._report_times.append(now)
        self._last_received_utc = datetime.now(timezone.utc)
        self._counts["reports"] += 1
        if first:
            for name in ("invalid_packets", "checksum_errors", "timeouts"):
                self.update_attribute(name, self._counts[name])
        if self._diagnostics_timer is not None:
            return
        if now >= self._next_diagnostics:
            self._publish_diagnostics()
        else:
            # One trailing callback publishes even the last report before silence.
            self._diagnostics_timer = loop.call_at(
                self._next_diagnostics, self._publish_diagnostics
            )

    def _publish_diagnostics(self):
        """No recurring timer or Zigbee polling. Keep the actual reception time."""
        self._diagnostics_timer = None
        self._next_diagnostics = asyncio.get_running_loop().time() + self._DIAGNOSTIC_PERIOD
        self.update_attribute("reports", self._counts["reports"])
        self.update_attribute(
            "last_report", self._last_received_utc.isoformat(timespec="seconds")
        )
        times = self._report_times
        if len(times) >= 2:
            # Ten reports span nine intervals. During warm-up use available pairs.
            mean_ms = round(1000 * (times[-1] - times[0]) / (len(times) - 1))
            self.update_attribute("interval", min(mean_ms, 0xFFFFFFFE))

    def receive_settings(self, raw):
        self._settings = None
        try:
            raw = bytes(raw)
            offsets = _offsets(raw)
        except (TypeError, ValueError, OverflowError) as err:
            _LOG.warning("MOES threshold editing blocked: %s", err)
            return
        self._settings = raw
        for key, (record, *_) in _LIMITS.items():
            pos = offsets[record]
            self.update_attribute(key, int.from_bytes(raw[pos:pos+2], "big"))
        if self._confirmation is not None and not self._confirmation.done():
            self._confirmation.set_result(raw)

    async def _send_dp(self, dp, data):
        mcu = self.endpoint.in_clusters[0xEF00]
        command = TuyaCommand(
            status=0, tsn=self.endpoint.device.application.get_sequence(),
            datapoints=[TuyaDatapointData(dp=dp, data=data)],
        )
        await mcu.command(mcu.mcu_write_command, command, expect_reply=False)

    async def _read_settings(self):
        mcu = self.endpoint.in_clusters[0xEF00]
        self._confirmation = asyncio.get_running_loop().create_future()
        try:
            await mcu.command(0x03, expect_reply=False)
            return await asyncio.wait_for(self._confirmation, timeout=12)
        finally:
            self._confirmation = None

    async def write_attributes(self, attributes, *args, **kwargs):
        ok = [[foundation.WriteAttributesStatusRecord(status=foundation.Status.SUCCESS)]]
        if len(attributes) != 1:
            raise ValueError("Change only one threshold at a time")
        attr, value = next(iter(attributes.items()))
        key = self.find_attribute(attr).name
        async with self._edit_lock:
            if key == "refresh_meter" and value == 1:
                data = TuyaData()
                data.dp_type = TuyaDPType.ENUM
                data.raw = bytes([1])
                await self._send_dp(44, data)
                return ok
            if key not in _LIMITS or self._settings is None:
                raise ValueError("Wait for a complete DP17 report")
            # Refuse stale writes. Query the meter again before each edit.
            before = await self._read_settings()
            if before != self._settings:
                raise ValueError("DP17 changed during read")
            patched = _patch_limit(before, key, value)
            if patched != before:
                data = TuyaData()
                data.dp_type = TuyaDPType.RAW
                data.raw = patched
                self._settings = None
                await self._send_dp(17, data)
                after = await self._read_settings()
                if after != patched:
                    raise ValueError("DP17 readback differs. Check the reported thresholds")
        return ok


class MeterMCU(TuyaMCUCluster):
    def _dp_2_attr_update(self, datapoint):
        super()._dp_2_attr_update(datapoint)
        if datapoint.dp == 17:
            self.endpoint.moes_controls.receive_settings(datapoint.data.payload)

    def handle_get_data(self, command):
        result = super().handle_get_data(command)
        if any(dp.dp in (6, 7, 8, 9, 49) for dp in command.datapoints):
            self.endpoint.moes_controls.measurement()
        return result

    handle_active_status_report = handle_get_data
    handle_active_status_report_alt = handle_get_data
    handle_set_data_response = handle_get_data


class MeterSegments(CustomCluster):
    """Receive the ED00 envelope, then dispatch its EF00 command 02 payload."""

    cluster_id = 0xED00
    ep_attribute = "moes_meter_segments"
    name = "Moes segmented reports"

    class ServerCommandDefs(BaseCommandDefs):
        begin: Final = foundation.ZCLCommandDef(id=0, schema=dict(_START))
        acknowledge: Final = foundation.ZCLCommandDef(
            id=1, schema={"zero": t.uint8_t, **_START}, manufacturer_code=None)
        next_part: Final = foundation.ZCLCommandDef(
            id=2, schema=dict(seq=t.uint16_t, position=t.uint32_t, maxlen=t.uint8_t),
            manufacturer_code=None)
        part: Final = foundation.ZCLCommandDef(id=3, schema=dict(_PART))
        complete: Final = foundation.ZCLCommandDef(
            id=4, schema=dict(zero0=t.uint8_t, seq=t.uint16_t, zero1=t.uint16_t),
            manufacturer_code=None)
        finish: Final = foundation.ZCLCommandDef(id=5, schema=dict(_END))

    class ClientCommandDefs(BaseCommandDefs):
        begin_reply: Final = foundation.ZCLCommandDef(id=0, schema=dict(_START))
        part_reply: Final = foundation.ZCLCommandDef(id=3, schema=dict(_PART))
        finish_reply: Final = foundation.ZCLCommandDef(id=5, schema=dict(_END))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pending_reports = {}

    async def _send_frames(self, *frames):
        for command_id, fields in frames:
            await self.command(command_id, **fields, expect_reply=False,
                               disable_default_response=True)

    @staticmethod
    def _request_part(seq, position):
        return 2, dict(seq=seq, position=position, maxlen=0x38)

    def handle_cluster_request(self, hdr, args, *, dst_addressing=None):
        cmd = int(hdr.command_id)
        if cmd not in (0, 3, 5) or not hasattr(args, "seq"):
            return
        if not hdr.frame_control.disable_default_response:
            self.send_default_rsp(hdr, status=foundation.Status.SUCCESS)
        now = time.monotonic()
        seq = int(args.seq)
        pending = self._pending_reports
        for key, (started, _, _) in list(pending.items()):
            if now - started > 60:
                pending.pop(key)
                self.endpoint.moes_controls.count_event("timeouts")
        if cmd == 5:
            pending.pop(seq, None)
            return
        if cmd == 0:
            if args.clusterid != 0xEF00 or args.cmd != 2 or not 2 <= args.length <= 4096:
                return
            if len(pending) >= 8 and seq not in pending:
                pending.pop(next(iter(pending)))
            pending[seq] = (now, int(args.length), bytearray())
            ack = {key: getattr(args, key) for key in _START}
            self.create_catching_task(self._send_frames(
                (1, dict(zero=0, **ack)), self._request_part(seq, 0)))
            return
        if seq not in pending:
            return
        _, size, buf = pending[seq]
        if args.position < len(buf):
            return  # repeated fragment
        part = bytes(args.msgpart)
        if (args.position != len(buf) or not part or len(buf) + len(part) > size
                or (sum(part) & 255) != args.msgpartcrc):
            pending.pop(seq)
            self.endpoint.moes_controls.count_event("invalid_packets")
            if (sum(part) & 255) != args.msgpartcrc:
                self.endpoint.moes_controls.count_event("checksum_errors")
            _LOG.warning("Moes ED00 invalid fragment, sequence %d", seq)
            return
        buf.extend(part)
        if len(buf) < size:
            self.create_catching_task(self._send_frames(self._request_part(seq, len(buf))))
            return
        pending.pop(seq)
        self.create_catching_task(self._send_frames(
            (4, dict(zero0=0, seq=seq, zero1=0))))
        try:
            # First two bytes are the transaction header. The Tuya decoder
            # uses function + uint8 length, so reject unsupported long fields.
            pos = 2
            while pos < size:
                if pos + 4 > size or buf[pos + 2] != 0:
                    raise ValueError("Invalid or oversized DP header")
                pos += 4 + buf[pos + 3]
            if pos != size or size == 2:
                raise ValueError("Incomplete or empty DP report")
            report, rest = TuyaCommand.deserialize(bytes(buf))
            if rest:
                raise ValueError("Unexpected trailing bytes")
        except (ValueError, TypeError, IndexError) as err:
            self.endpoint.moes_controls.count_event("invalid_packets")
            _LOG.warning("Moes ED00 decode failed: %s", err)
            return
        _LOG.debug("Moes ED00 received DPs %s", [int(d.dp) for d in report.datapoints])
        self.endpoint.in_clusters[0xEF00].handle_get_data(report)



def _s16(v: int) -> int:
    return max(-32768, min(32767, int(v)))


def _u16(v: int) -> int:
    return max(0, min(65535, int(v)))


def _phase(raw) -> dict:
    """Decode 18-byte phase frame (DP6/7/8)."""
    return _decode_phase(bytes(raw))


@lru_cache(maxsize=12)
def _decode_phase(b):
    if len(b) != 18 or b[0] != 0x02 or b[1] != 0x0F:
        raise ValueError(f"Unexpected phase frame: {b.hex()}")
    u24 = lambda o: (b[o] << 16) | (b[o + 1] << 8) | b[o + 2]
    flags = b[17]
    return {
        "voltage": int.from_bytes(b[2:4], "big"),  # 0.1 V
        "current": (-1 if flags & 1 else 1) * u24(4),  # mA
        "power": (-1 if flags & 2 else 1) * u24(7),  # W
        "reactive": (-1 if flags & 4 else 1) * u24(10),  # var
        "apparent": u24(13),  # VA
        "pf": b[16],  # %
    }


class TuyaElectricalMeasurement(ElectricalMeasurement, TuyaLocalCluster):
    """Electrical measurement, units: 0.1 V, mA, W."""

    _CONSTANT_ATTRIBUTES = {
        # DP49 reports hundredths of a Hz. Let ZHA scale it once.
        ElectricalMeasurement.AttributeDefs.ac_frequency_multiplier.id: 1,
        ElectricalMeasurement.AttributeDefs.ac_frequency_divisor.id: 100,
        ElectricalMeasurement.AttributeDefs.ac_voltage_multiplier.id: 1,
        ElectricalMeasurement.AttributeDefs.ac_voltage_divisor.id: 10,
        ElectricalMeasurement.AttributeDefs.ac_current_multiplier.id: 1,
        ElectricalMeasurement.AttributeDefs.ac_current_divisor.id: 1000,
        ElectricalMeasurement.AttributeDefs.ac_power_multiplier.id: 1,
        ElectricalMeasurement.AttributeDefs.ac_power_divisor.id: 1,
    }
    _last_query = 0.0

    async def read_attributes(self, attributes, *args, **kwargs):
        now = time.monotonic()
        if now - self._last_query > 10:
            self._last_query = now
            mcu = self.endpoint.device.endpoints[1].tuya_manufacturer
            try:
                await mcu.command(0x03, expect_reply=False)
            except Exception:
                _LOG.debug("MOES query failed", exc_info=True)
        return await super().read_attributes(attributes, *args, **kwargs)


class TuyaMetering(Metering, TuyaLocalCluster):
    """Metering: summation in Wh (kWh with divisor 1000), demand in W."""

    _CONSTANT_ATTRIBUTES = {
        Metering.AttributeDefs.unit_of_measure.id: 0,  # kWh / kW
        Metering.AttributeDefs.multiplier.id: 1,
        Metering.AttributeDefs.divisor.id: 1000,
        Metering.AttributeDefs.metering_device_type.id: 0,  # electric
    }


EM = ElectricalMeasurement.ep_attribute
MT = Metering.ep_attribute


def _phase_mappings(suffix: str, key_idx: int):
    """Mappings for one phase; suffix '' / '_ph_b' / '_ph_c'."""
    def m(attr, fn):
        return DPToAttributeMapping(EM, f"{attr}{suffix}", converter=fn)

    return [
        m("rms_voltage", lambda x: _u16(_phase(x)["voltage"])),
        m("rms_current", lambda x: _u16(abs(_phase(x)["current"]))),
        m("active_power", lambda x: _s16(_phase(x)["power"])),
        m("reactive_power", lambda x: _s16(_phase(x)["reactive"])),
        m("apparent_power", lambda x: _u16(_phase(x)["apparent"])),
        m("power_factor", lambda x: _phase(x)["pf"]),
    ]


# DP10 is a meter-wide bit mask. It contains no phase identity.
def _alarm_text(value):
    mask = int(value)
    if not mask:
        return "Normal"
    labels = [
        label for bit, label in (
            (0x01, "Overcurrent"),
            (0x04, "Overvoltage"),
            (0x08, "Undervoltage"),
        ) if mask & bit
    ]
    extra = mask & ~0x0D
    if extra:
        labels.append(f"Unknown bits 0x{extra:02X}")
    return " + ".join(labels)


# DP17 consists of four-byte records: ID, flag, big-endian uint16.
# Ignore the flag for display. The read-only sensors never infer defaults.
def _threshold_reader(record_id):
    def read(raw):
        if not isinstance(raw, (bytes, bytearray, list, tuple)):
            return None
        try:
            frame = bytes(raw)
        except (ValueError, TypeError, OverflowError):
            return None
        if not frame or len(frame) % 4:
            return None
        for offset in range(len(frame) - 4, -1, -4):
            if frame[offset] == record_id:
                return int.from_bytes(frame[offset + 2:offset + 4], "big")
        return None

    return read


def _installed_version(value):
    # Same representation as ZHA's FirmwareUpdateEntity._get_cluster_version.
    if value is None or int(value) == 0xFFFFFFFF:
        return None
    return f"0x{int(value):08x}"


_meter = (
    TuyaQuirkBuilder("_TZE284_cf4b5ktf", "TS0601")
    .tuya_enchantment(data_query_spell=True)
    .replaces(MeterSegments)
    .adds(MeterControls)
    .adds(TuyaElectricalMeasurement)
    .adds(TuyaMetering)
    # Total energy: DP1, 0.01 kWh -> Wh
    .tuya_dp(
        dp_id=1,
        ep_attribute=MT,
        attribute_name="current_summ_delivered",
        converter=lambda x: int(x) * 10,
    )
    # Total active power: DP9, W
    .tuya_dp(
        dp_id=9,
        ep_attribute=MT,
        attribute_name="instantaneous_demand",
        converter=lambda x: int(x),
    )
    # Per phase
    .tuya_dp_multi(dp_id=6, attribute_mapping=_phase_mappings("", 1))
    .tuya_dp_multi(dp_id=7, attribute_mapping=_phase_mappings("_ph_b", 2))
    .tuya_dp_multi(dp_id=8, attribute_mapping=_phase_mappings("_ph_c", 3))
    # Alarm status bitmap (DP10): 0x01 over-current, 0x04 over-voltage, 0x08 under-voltage
    .tuya_sensor(
        dp_id=10,
        attribute_name="alarm_status",
        type=t.uint32_t,
        converter=lambda x: int(x),
        entity_type=EntityType.DIAGNOSTIC,
        translation_key="moes_alarm_code",
        fallback_name="Alarm code",
    )
    # Reuse the V2 numeric attribute for a distinct text entity.
    .sensor(
        cluster_id=0xEF00,
        attribute_name="alarm_status",
        unique_id_suffix="moes_alarm_description",
        attribute_converter=_alarm_text,
        entity_type=EntityType.DIAGNOSTIC,
        translation_key="moes_alarm_description",
        fallback_name="Alarm description",
    )
    .tuya_dp_attribute(
        dp_id=17,
        attribute_name="moes_alarm_settings",
        type=t.LVBytes,
        access=foundation.ZCLAttributeAccess.Read | foundation.ZCLAttributeAccess.Report,
    )
    .sensor(
        cluster_id=Ota.cluster_id,
        cluster_type=ClusterType.Client,
        attribute_name="current_file_version",
        unique_id_suffix="moes_installed_firmware",
        attribute_converter=_installed_version,
        entity_type=EntityType.DIAGNOSTIC,
        translation_key="moes_installed_firmware",
        fallback_name="Installed firmware",
    )
    .change_entity_metadata(
        endpoint_id=1,
        cluster_id=Ota.cluster_id,
        cluster_type=ClusterType.Client,
        function=lambda entity: getattr(entity, "PLATFORM", None) == "update",
        new_translation_key="moes_firmware_update",
        new_fallback_name="Firmware update",
    )
    .tuya_dp(
        dp_id=49,
        ep_attribute=EM,
        attribute_name="ac_frequency",
        converter=int,
    )
    .tuya_sensor(
        dp_id=2, attribute_name="reverse_energy", type=t.uint32_t,
        converter=int, divisor=100, unit="kWh",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        translation_key="moes_reverse_energy", fallback_name="Exported energy",
    )
    .tuya_sensor(
        dp_id=47, attribute_name="total_reactive_power", type=t.int32s,
        converter=int, divisor=1, unit="var",
        device_class=SensorDeviceClass.REACTIVE_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        translation_key="moes_total_reactive_power", fallback_name="Total reactive power",
    )
    .tuya_sensor(
        dp_id=48, attribute_name="total_apparent_power", type=t.uint32_t,
        converter=int, divisor=1, unit="VA",
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        translation_key="moes_total_apparent_power", fallback_name="Total apparent power",
    )
    .tuya_sensor(
        dp_id=51, attribute_name="combined_energy", type=t.uint32_t,
        converter=int, divisor=100, unit="kWh",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        translation_key="moes_combined_energy", fallback_name="Combined energy",
    )
    .tuya_sensor(
        dp_id=53, attribute_name="total_power_factor", type=t.uint32_t,
        converter=int, divisor=1, unit="%",
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        translation_key="moes_total_power_factor", fallback_name="Total power factor",
    )
)


# The native phase A active power entity has no unique ID suffix.
# Match the ZCL attribute instead, leaving the registry IDs untouched.
def _matches_attribute(attribute):
    def matches(entity):
        return getattr(entity, "_attribute_name", None) == attribute

    return matches


for _line, _suffix in (("L1", ""), ("L2", "_ph_b"), ("L3", "_ph_c")):
    for _attr, _label in (
        ("rms_current", "Current"),
        ("active_power", "Power"),
        ("power_factor", "Power factor"),
        ("rms_voltage", "Voltage"),
    ):
        _meter.change_entity_metadata(
            endpoint_id=1,
            cluster_id=ElectricalMeasurement.cluster_id,
            function=_matches_attribute(_attr + _suffix),
            new_translation_key=f"moes_{_attr}_{_line.lower()}",
            new_fallback_name=f"{_label} {_line}",
        )

# Each converter derives a separate read-only sensor from the same raw report.
for _record, _key, _title, _unit, _device_class in (
    (1, "over_current", "Overcurrent threshold", "A", SensorDeviceClass.CURRENT),
    (3, "over_voltage", "Overvoltage threshold", "V", SensorDeviceClass.VOLTAGE),
    (4, "under_voltage", "Undervoltage threshold", "V", SensorDeviceClass.VOLTAGE),
):
    _meter.sensor(
        cluster_id=0xEF00,
        attribute_name="moes_alarm_settings",
        unique_id_suffix=f"moes_{_key}_threshold",
        attribute_converter=_threshold_reader(_record),
        device_class=_device_class,
        unit=_unit,
        suggested_display_precision=0,
        entity_type=EntityType.DIAGNOSTIC,
        translation_key=f"moes_{_key}_threshold",
        fallback_name=_title,
    )

for _key, (_, _low, _high, _unit, _title) in _LIMITS.items():
    _meter.number(
        attribute_name=_key, cluster_id=MeterControls.cluster_id,
        min_value=_low, max_value=_high, step=1, mode="box", unit=_unit,
        entity_type=EntityType.CONFIG, attribute_initialized_from_cache=False,
        translation_key=f"moes_set_{_key}", fallback_name=f"Set {_title.lower()}",
    )

_meter.write_attr_button(
    attribute_name="refresh_meter", attribute_value=1,
    cluster_id=MeterControls.cluster_id, entity_type=EntityType.STANDARD,
    translation_key="moes_refresh", fallback_name="Refresh measurements",
)

for _key, _title, _unit in (
    ("reports", "Measurement reports", None),
    ("last_report", "Last measurement (UTC)", None),
    ("interval", "Reporting interval", "ms"),
    ("invalid_packets", "Invalid ED00 packets", None),
    ("checksum_errors", "ED00 checksum errors", None),
    ("timeouts", "ED00 timeouts", None),
):
    _meter.sensor(
        attribute_name=_key, cluster_id=MeterControls.cluster_id,
        suggested_display_precision=0, unit=_unit, entity_type=EntityType.DIAGNOSTIC,
        attribute_initialized_from_cache=False,
        translation_key=f"moes_{_key}", fallback_name=_title,
    )

for _line, _suffix in (("L1", ""), ("L2", "_ph_b"), ("L3", "_ph_c")):
    for _attr, _label, _unit, _dc in (
        ("reactive_power", "Reactive power", "var", SensorDeviceClass.REACTIVE_POWER),
        ("apparent_power", "Apparent power", "VA", SensorDeviceClass.APPARENT_POWER),
    ):
        _target = _attr + _suffix
        if _target == "apparent_power":
            continue  # L1 already has a native entity
        _meter.sensor(
            cluster_id=ElectricalMeasurement.cluster_id, attribute_name=_target,
            unique_id_suffix=f"moes_{_target}", unit=_unit, device_class=_dc,
            state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0,
            translation_key=f"moes_{_target}", fallback_name=f"{_label} {_line}",
        )

for _cluster, _key, _title in (
    (ElectricalMeasurement, "apparent_power", "Apparent power L1"),
    (Metering, "current_summ_delivered", "Imported energy"),
    (Metering, "instantaneous_demand", "Total active power"),
):
    _meter.change_entity_metadata(
        endpoint_id=1, cluster_id=_cluster.cluster_id, function=_matches_attribute(_key),
        new_translation_key=f"moes_{_key}", new_fallback_name=_title,
    )

_meter.add_to_registry(replacement_cluster=MeterMCU)
