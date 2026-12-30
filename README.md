# Home Assistant

## Midea · Outdoor temperature sensors

**Merged into Home Assistant Core’s `dev` branch on 30 December 2026** via [PR #199235](https://github.com/home-assistant/core/pull/199235). The fix adds outdoor coil temperature (T3) and distinguishes outdoor ambient temperature (T4) from the existing outdoor temperature sensor. Use the workaround only on affected versions.

[Check your version and roll back](midea/) · [Magyar útmutató](midea/#magyar-útmutató)

## MOES ZM-3P63M · ZHA quirk v2.3

[Download Python file](https://raw.githubusercontent.com/sclgroup/Home-Assistant/main/custom_zha_quirks/moes_ts0601_3ph_meter_v2.py) · [View source](custom_zha_quirks/moes_ts0601_3ph_meter_v2.py) · [Magyar telepítési útmutató](#telepítés)

This community update to [rosicenko’s original ZHA quirk](https://github.com/zigpy/zha-device-handlers/issues/5117#issuecomment-6196655057) fixes missing measurements on the MOES ZM-3P63M three-phase Zigbee energy meter. It runs locally in Home Assistant through ZHA.

Check **Manage Zigbee device → Signature** before installing. Both identifiers must match.

| Field | Supported value |
| --- | --- |
| Manufacturer | `_TZE284_cf4b5ktf` |
| Model | `TS0601` |

### New in v2.3

- **Configuration** lets you edit one alarm threshold at a time. The supported ranges are 1–63 A for overcurrent, 230–300 V for overvoltage and 90–190 V for undervoltage. Wait for a complete DP17 report before editing. The quirk reads the settings before writing, preserves the other fields and checks the result. If a request times out, check the reported values before retrying.
- **Refresh measurements** requests a new report via DP44. Per-phase reactive and apparent power are available for L1, L2 and L3.
- **Last measurement (UTC)** shows the reception time. **Measurement reports** counts reports for this session. **Reporting interval** averages the gaps between the last ten reports in milliseconds. These three diagnostics update on the first report where applicable and then at most once per minute, without extra polling. Measurement values and error counters are independent of this limit.

The **Diagnostic** section retains the reported thresholds, alarms and installed firmware.

| Entity | Source | Meaning |
| --- | --- | --- |
| Overcurrent threshold | DP17, record 1 | Current limit in A |
| Overvoltage threshold | DP17, record 3 | Upper voltage limit in V |
| Undervoltage threshold | DP17, record 4 | Lower voltage limit in V |
| Alarm code | DP10 | Original numeric bitmask for automations |
| Alarm description | DP10 | All active alarms in plain language |
| Installed firmware | Zigbee OTA cluster | Installed file version in hexadecimal |

Alarm bits add up. **1** means overcurrent, **4** overvoltage and **8** undervoltage. For example, **9** means overcurrent and undervoltage. Zero means normal. Unknown bits appear in hexadecimal. DP10 does not identify a phase.

**Firmware update** may show *Unknown* while the installed version is known. The update entity needs information about the available version too. A missing threshold stays unknown until the meter reports it.

### Metering features

- Reassembles segmented reports on cluster `0xED00`, checks each fragment's checksum and passes complete reports to the Tuya `0xEF00` handler.
- Maps DP49 directly to **AC frequency**. A raw value of 5000 represents 50 Hz. The scale of 0.01 Hz does not establish the meter's measurement accuracy or reporting interval.
- Labels current, active power, power factor and voltage consistently as **L1**, **L2** and **L3**.
- Adds exported energy, combined energy, total reactive power, total apparent power and total power factor. Keep imported and exported energy separate when configuring the Energy dashboard.

### Installation

1. Back up your configuration. Move older copies of this meter's quirk outside the custom quirks directory.
2. Save [the Python file](custom_zha_quirks/moes_ts0601_3ph_meter_v2.py) in `/config/custom_zha_quirks/`. If you already use another custom quirks directory, keep your existing path.
3. In `configuration.yaml`, merge the following setting into the existing `zha` section or create it once.

```yaml
zha:
  custom_quirks_path: /config/custom_zha_quirks/
```

4. Check the configuration and restart Home Assistant. On Home Assistant OS, use `ha core check && ha core restart`.
5. Check the logs for import errors and wait for a meter report. If upgrading from the extended version, change any dashboard cards or automations that used **Grid frequency** to **AC frequency**.

To roll back, replace the quirk with [v2.2](https://github.com/sclgroup/Home-Assistant/releases/tag/v2.2) and restart Home Assistant. This does not undo settings saved on the meter.

### Telepítés

A v2.3-ban a **Configuration** részen állíthatod a túláram (1–63 A), a túlfeszültség (230–300 V) és az alulfeszültség (90–190 V) riasztási küszöbét. Várd meg a teljes DP17-jelentést, majd egyszerre egy értéket módosíts. A quirk írás előtt és után is lekéri a beállításokat. Időtúllépés esetén újabb próbálkozás előtt ellenőrizd a **Diagnostic** részen a mérő által visszajelzett értékeket. A korábbi quirk visszaállítása a mérőben mentett beállításokat nem vonja vissza.

A **Refresh measurements** gombbal friss mérést kérhetsz. A meddő és a látszólagos teljesítmény fázisonként is elérhető. Az utolsó jelentés vételi ideje, a jelentésszám és az utolsó tíz jelentésből számolt átlagos időköz legfeljebb percenként frissül. A mérések és a hibaszámlálók ettől függetlenül frissülnek.

A **Diagnostic** részen az **Alarm code** mellett az **Alarm description** szövegesen is jelzi a riasztásokat. A 8-as kód alulfeszültséget jelent, az érintett fázist a kód nem azonosítja. Az **Installed firmware** a telepített verziót mutatja, a **Firmware update** a frissítés állapotát.

A javított változat a MOES ZM-3P63M háromfázisú fogyasztásmérőhöz készült. Telepítés előtt ellenőrizd a fenti két Zigbee-azonosítót.

1. Készíts mentést, majd a korábbi quirköt helyezd át a betöltött könyvtáron kívülre.
2. Mentsd a [Python-fájlt](custom_zha_quirks/moes_ts0601_3ph_meter_v2.py) a `/config/custom_zha_quirks/` könyvtárba vagy a már beállított saját könyvtáradba.
3. A fenti YAML-beállítást a `configuration.yaml` fájlban add meg. Ha már van `zha:` szakasz, abba illeszd a beállítást.
4. Ellenőrizd a konfigurációt, indítsd újra a Home Assistantot, majd várd meg a mérő következő jelentését.
5. A korábbi **Grid frequency** helyett az **AC frequency** entitást használd a kártyákon és az automatizmusokban.

### Sources and credits

- [rosicenko’s original Python code in zha-device-handlers #5117](https://github.com/zigpy/zha-device-handlers/issues/5117#issuecomment-6196655057) is the basis of this version.
- [HomeBrainz product page and original download](https://www.homebrainz.shop/en/p/moes-zm-3p63m-zigbee-three-phase-energy-meter-63a) supplied the original `moes_ts0601_3ph_meter.py.zip`.
- [Zigbee2MQTT discussion #32948](https://github.com/Koenkk/zigbee2mqtt/issues/32948) documents the segmented transfer protocol. The [ZM7LT3 converter in moes.ts](https://github.com/Koenkk/zigbee-herdsman-converters/blob/master/src/devices/moes.ts) provided the protocol and datapoint mapping reference. The Python file includes the upstream MIT notice for those portions.

### Contributors

- [sclgroup](https://github.com/sclgroup) specified the changes, supplied device logs and tested v2.3 Preview 2 on a physical MOES ZM-3P63M in Home Assistant.
- OpenAI ChatGPT (Codex) helped port the segmented Zigbee report handling to Python, implement the additional datapoint mappings, route DP49 to the standard AC frequency sensor, label the phases L1–L3, decode alarm and threshold data, implement threshold editing, manual refresh and diagnostics and write the documentation.

Maintained by [sclgroup](https://github.com/sclgroup) as an independent community modification.
