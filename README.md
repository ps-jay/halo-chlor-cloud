# AstralPool Halo Cloud

<!-- markdownlint-disable MD013 MD028 MD033 -->

> [!CAUTION]
> **Stop before installing this. This is work in progress, pre-release software.**
>
> This integration may break at any time. There is no stability promise, no warranty, and no vendor support path.
>
> **This fork requires Halo Chlor firmware `2.7` or newer.** The controller reports its version in `buildinfo.pbver` during cloud connection, and the Firmware Version sensor shows it. Older firmware is not supported. Controller variants, regions, and accessory combinations are untested. See [Firmware Compatibility](#firmware-compatibility).
>
> **If your firmware allows it, a BLE-based integration is the better choice.** The cloud path is contended, brittle, depends on internet access, and depends on Astral's servers. The vendor backend appears to allow very limited simultaneous sessions. Firmware `2.7` and newer, which this fork requires, blocks third-party BLE pairing (see [Firmware Compatibility](#firmware-compatibility)), so the cloud is the only route there.
>
> **DO NOT run this integration and a BLE integration against the same chlorinator at the same time. Pick one.** Running both can cause cloud disconnects, BLE pairing failures, and unpredictable controller state.
>
> This project is not affiliated with AstralPool, Astral, Fluidra, or Astral Labs. Astral can change the backend or device protocol at any time and this may stop working.

<p align="center">
  <img src="https://raw.githubusercontent.com/ps-jay/halo-chlor-cloud/main/brand/logo.png" alt="AstralPool Halo Cloud logo" width="540">
</p>

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz/)
[![Home Assistant Custom Integration](https://img.shields.io/badge/Home%20Assistant-Custom%20Integration-41BDF5.svg)](https://www.home-assistant.io/)

> [!IMPORTANT]
> After downloading, installing, or updating this integration through HACS, restart Home Assistant before adding or reloading the integration.

## What It Does

AstralPool Halo Cloud is an unofficial Home Assistant custom integration for AstralPool Halo chlorinators. It is cloud-first: normal operation uses the vendor cloud WebSocket at `iot.connectmypool.com.au`. On firmware `2.7` and newer, which this fork requires, you enter the controller's cloud credentials, because BLE onboarding cannot complete on that firmware and this fork does not include it. By default one cloud session is held open permanently; an optional on-demand mode connects only when needed so the vendor app is not locked out.

The integration exposes 162 Home Assistant entities (86 sensors, 49 binary sensors, 11 selects, 6 numbers, 9 buttons, 1 switch), five `astralpool_halo_cloud.*` service calls, and bundled Lovelace cards for timer/schedule editing.

> [!NOTE]
> In this pre-release build **all entities are enabled by default** to make the full surface easy to review while testing. A curated long-term default-disabled set (mostly per-flag diagnostics and raw read-backs) is documented in `docs/DEFAULT_DISABLED_ENTITIES.md` and will be restored before a stable release. Disable any you do not want from the device page in the meantime.

### About this fork

This repository is a fork of [robmarkoski/pychlorinator-cloud](https://github.com/robmarkoski/pychlorinator-cloud). Compared with upstream it adds:

- **Setup by entering the cloud credentials**, with **BLE onboarding removed**. Firmware `2.7`+ blocks third-party BLE pairing, so that path could never complete (based on [@davidbell81](https://github.com/davidbell81)'s work).
- **On-demand connection mode** and a **Stay Connected** switch, so Home Assistant does not hold the single cloud session permanently. See [On-demand connection](#on-demand-connection).
- **Acid dosing in millilitres** for firmware 2.7 (from [upstream PR #5](https://github.com/robmarkoski/pychlorinator-cloud/pull/5) by trevvv123), with support for older firmware removed.
- A minimum of Home Assistant `2026.11.0` and Python `3.14.2`, and tests that run against real Home Assistant in CI.

## Current Status

| Area | Status | Notes |
| --- | --- | --- |
| Cloud connection and live updates | Working on one controller | Uses the vendor WebSocket signalling path. The client mimics the vendor's post-connect "vomit" handshake (`0x006B` + `0x0005`) and uses an escalating post-disconnect cooldown; a multi-day soak on one controller held mostly 15–30 minute sessions with automatic recovery from the relay's periodic kicks. Cloud contention is still the main reliability risk. |
| Acid reservoir tracking | Implemented | HA-side estimate of remaining acid, driven by the controller's daily dosing (there is no tank-level sensor in the protocol). Set your bottle size, press **Log Acid Refill** when you replace it, and the integration tracks remaining volume, % left, used-today, average daily use, and days remaining. The controller's daily dosing counter is read directly in millilitres (firmware 2.7+), matching the panel's "Dosing Pump: N ml today". |
| BLE onboarding | Removed | Firmware `2.7`+ blocks third-party BLE pairing, so the code that attempted it was removed. Entries created by earlier BLE pairing keep working, as they only ever needed the cloud credentials. See [Firmware Compatibility](#firmware-compatibility). |
| Credential entry | Implemented | The only setup path: serial number, username and password, checked by logging in to the cloud before the entry is created, and re-requested through a re-authentication prompt if the cloud later rejects them. |
| On-demand connection and Stay Connected switch | Implemented, not verified on hardware | Connects only to send a command or refresh state, then releases the chlorinator. Whether frequent client-initiated disconnects affect the cloud relay is not established. See [On-demand connection](#on-demand-connection). |
| Read-only telemetry | Best covered area | Core state, chemistry, pump, heater, timer readback, lights, and diagnostics are parsed. |
| System mode write | Implemented, experimental | `Auto -> On -> Auto` has been live tested. Treat `Off` carefully. Known revert/reliability issues are still being investigated. |
| Pump speed write | Implemented, experimental | Manual `Low` / `Medium` / `High` writes exist. They force manual/on behavior and can still revert unexpectedly. |
| pH and ORP setpoint writes | Implemented, experimental | Bounds are checked, but broader live validation is still needed. |
| Heater writes | Implemented, experimental | Heater mode and target temperature are exposed if the controller reports heater data. |
| Acid dosing hold | Implemented, high risk | Resume / hold-for-period control plus the acid reservoir estimate (see below). Use normal water testing as ground truth. |
| Light, Blade, and Jets writes | Implemented, hardware dependent | Off/Auto/On for Blade and Jets, plus light mode. Disabled by default; only enable if your controller has the accessory. Blade/Jets live state is now read back from the controller (`0x00C9`), so the selects reflect real state, not just last-write. |
| Light colour / effect | Implemented, hardware dependent | `set_light_colour` / `synchronise_light_colour` services drive per-zone colour/effect, mapped per light model. Only applies to colour-capable light models. |
| Custom equipment names | Implemented | Built-in valve/GPO labels resolve to user-configured custom names where the controller emits them. Falls back to enum labels gracefully. |
| Maintenance programs | Implemented, experimental | Abort and Sanitise Until Tomorrow are buttons. Filter For Period and Sanitise For Period are fixed-duration selects using the same time increments as Acid Dosing Hold. |
| Last-known value persistence | Implemented | Most live values restore from the previous HA session on restart. Live-only values (heater setpoint, chemistry watermarks, timer pump speed) stay Unknown until first refresh by design. |
| Error code labels | Decoded from vendor app | 77 codes across Hardware / Sensor / Pump / Heater / Chemistry / Lighting / Solar / Cell / Flow / Acid / Firmware categories. Each carries severity (Information / Warning / Fault), category, reason, and recommended action. |
| Timer/schedule reads | Implemented, diagnostic | Schedule metadata and slot readback exist. |
| Timer/schedule writes | Implemented, experimental | Equipment timers (8 slots/season), lighting timers (2 slots/season), and the heat-demand window are all writable via services and the bundled card. |
| Bundled Lovelace cards | Implemented, experimental | `custom:halo-timer-card` edits equipment timers, lighting timers, and the heat-demand window (mode tabs). `custom:halo-schedule-view` visualises active timer slots. |
| Local/LAN mode | Not exposed in Home Assistant | Low-level library code exists, but this HA integration is cloud-first. |

## Entity Catalogue

Home Assistant builds an entity ID from the **device name** chosen during setup plus the entity's **display name**. The default device name is `Halo <serial>`, which gives the prefix `halo_<serial>`.

The tables below list each entity's **key**, the stable suffix of its unique ID (`<serial>_<key>`). The key is often not the same as the display name, so it is not always the end of the entity ID. For example (substitute your serial for `<SERIAL>`):

```text
sensor.halo_<SERIAL>_ph                       key: ph_measurement
select.halo_<SERIAL>_system_mode              key: mode_select
number.halo_<SERIAL>_ph_setpoint              key: ph_setpoint_control
binary_sensor.halo_<SERIAL>_cloud_connected   key: connected
button.halo_<SERIAL>_pause_cloud_connection   key: pause_cloud_connection
switch.halo_<SERIAL>_stay_connected           key: stay_connected_switch
```

To find an entity's ID, open **Settings → Devices & services → AstralPool Halo Cloud** and select the device. If you rename the device the prefix changes, and an entity that already has an ID in your registry keeps it.

### System Control Writes

These are the entities users actively interact with. Cloud-backed writes need a cloud session. In persistent mode it must already be connected; in on-demand mode one is opened when you use the control.

| Entity keys | Type | Stability |
| --- | --- | --- |
| `mode_select` | select | Experimental. `Auto -> On -> Auto` has been tested on one controller. Pump/system mode revert behavior is still under investigation. |
| `pump_speed_select` | select | Experimental. Manual `Low`, `Medium`, and `High` writes exist, but reliability is still under investigation. |
| `heater_mode_select`, `heater_setpoint_control` | select, number | Experimental. Requires heater data from the controller. |
| `ph_setpoint_control`, `orp_setpoint_control` | number | Experimental. Uses guarded setpoint writes and controller-reported bounds when available. |
| `light_mode_select`, `blade_mode_select`, `jets_mode_select` | select | Experimental, accessory-dependent, disabled by default. |
| `acid_dosing_select` | select | Experimental, disabled by default. Dosing controls are not a substitute for water testing. |
| `connection_pause_select`, `connection_pause_minutes` | select, number | Local HA controls for temporarily releasing the cloud connection. Useful when opening the vendor app. |
| `filter_for_period`, `sanitise_for_period` | select | Fixed-duration maintenance program starts. Options match the Acid Dosing Hold time increments. |
| `pause_cloud_connection`, `resume_cloud_connection` | button | Local HA controls for the same cloud-session release workflow. |
| `stay_connected_switch` | switch | Local HA control. On keeps one cloud session open; off connects only when needed. See [On-demand connection](#on-demand-connection). |
| `dismiss_info_message` | button | Dismisses the controller's current info/error message (named *Hide Error*). |
| `sync_controller_time` | button | Experimental. Writes controller date/time from Home Assistant host time. |

### Live State Sensors

| Purpose | Entity keys |
| --- | --- |
| Core state | `mode`, `current_operating_speed`, `pump_speed`, `last_update`, `connected` |
| Messages | `info_message`, `error_message`, `timer_info` |
| Chemistry | `ph_measurement`, `orp_measurement`, `chlorine_status`, `ph_status`, `ph_setpoint`, `orp_setpoint`, `acid_setpoint`, `pool_chlorine_setpoint`, `spa_chlorine_setpoint` |
| Temperature | `water_temperature`, `water_temperature_precise`, `heater_water_temperature` |
| Heater | `heater_mode`, `heater_setpoint` |
| Timers | `controller_datetime`, `timer_profile_index`, `timer_next_profile_index`, `active_timer_slot`, `timer_pump_speed`, `timer_season`, `priming_countdown`, `filter_sanitise_remaining` |
| Cloud/session helpers | `connection_pause_minutes`, `acid_dosing_hold_remaining` |

### Light Zones

| Purpose | Entity keys |
| --- | --- |
| Per-zone on/off state | `light_zone1_on`, `light_zone2_on`, `light_zone3_on`, `light_zone4_on` |
| Per-zone manual mode | `zone1_manual_mode`, `zone2_manual_mode`, `zone3_manual_mode`, `zone4_manual_mode` |
| Per-zone active source | `zone1_active_source`, `zone2_active_source`, `zone3_active_source`, `zone4_active_source` |
| Timer readback | `lighting_timer_slots` |

### Binary State Flags

| Purpose | Entity keys |
| --- | --- |
| Connection and pump | `connected`, `pump_operating`, `pump_priming` |
| Cell and chemistry validity | `cell_operating`, `cell_disabled`, `cell_reversed`, `cell_reversing`, `chemistry_values_current`, `chemistry_values_valid` |
| Heater | `heater_on`, `heater_cooldown_active` |
| Flow and salt | `no_flow`, `low_salt`, `high_salt` |
| Operating states | `sanitising_active`, `filtering_only`, `sampling_active`, `sampling_only`, `standby`, `backwashing`, `spa_selection` |
| Dosing | `manual_acid_dose_active`, `dosing_pump_on`, `dosing_disabled`, `daily_acid_dose_limit_reached` |
| Limits and warnings | `low_speed_no_chlorinating`, `reduced_output_low_temperature`, `cooling_fan_on`, `ai_mode_active`, `sanitising_until_next_timer_tomorrow` |

### Diagnostics

These are intended for advanced troubleshooting (see the pre-release note above about default-enabled state).

| Purpose | Entity keys |
| --- | --- |
| Protocol and access | `access_level`, `protocol_version`, `firmware_version`, `wifi_rssi` (WiFi signal strength) |
| Cell and board | `cell_level`, `cell_current`, `cell_reversal_count`, `cell_running_hours`, `low_salt_cell_running_hours`, `board_temperature`, `filter_pump_minutes_today`, `power_board_runtime_hours` |
| Chemistry watermarks | `highest_ph_measured`, `lowest_ph_measured`, `highest_orp_measured`, `lowest_orp_measured` |
| Control model | `ph_control_type`, `chlorine_control_type`, `pool_volume`, `litres_left_to_filter`, `salt_error_raw` |
| Heater diagnostics | `heat_pump_mode`, `heater_pump_mode`, `heater_error`, `heater_message` (with `detail` attribute) |
| Gas-heater status flags | `heater_flame`, `heater_pressure`, `heater_gas_valve`, `heater_lockout`, `heater_service_required` (binary sensors; most relevant to gas heaters) |
| Heat-demand schedule | `heat_demand_schedule` (sensor, window summary + attributes), `heat_demand_enabled`, `heat_demand_window_enabled`, `heat_demand_activated` (binary sensors) |
| Solar (accessory-dependent, disabled by default) | `solar_roof_temperature`, `solar_water_temperature`, `solar_mode`, `solar_message` (sensors); `solar_pump`, `solar_flush_active` (binary sensors) |
| Time drift | `time_drift`, `time_drift_threshold` |
| Timers | `equipment_timer_summary`, `equipment_timer_slots`, `equipment_timer_active_slots`, `active_timer_slot` |
| Valves | `valve_0_active`, `valve_1_active` |
| Equipment names | `gpo1_name` to `gpo4_name`, `valve1_name` to `valve4_name` (each with `is_custom_name` attribute) |
| Controller notices | `controller_notice_active`, `controller_fault_active` (`error_message` carries `severity`, `category`, `reason`, `recommended_action`, `raw_code` attributes) |

### Maintenance

| Purpose | Entity keys |
| --- | --- |
| One-shot actions | `button.halo_<SERIAL>_abort_maintenance_task`, `button.halo_<SERIAL>_sanitise_until_tomorrow` |
| Fixed-duration maintenance programs | `select.halo_<SERIAL>_filter_for_period`, `select.halo_<SERIAL>_sanitise_for_period` |
| Force optional refresh | `button.halo_<SERIAL>_refresh_optional_values` (30-second rate limit) |

### Acid Reservoir

The controller reports the acid dosed today (`0x0259`, in millilitres on firmware 2.7+) but has no tank-level sensor, so remaining acid is estimated HA-side. Set your bottle size and log a refill; the integration decrements the estimate as the controller doses and resets across the controller's daily rollover.

| Purpose | Entity keys |
| --- | --- |
| Configure + refill | `number.halo_<SERIAL>_acid_bottle_size` (litres), `button.halo_<SERIAL>_log_acid_refill` (reset estimate to full + stamp the time) |
| Reservoir estimate | `acid_remaining` (L), `acid_remaining_percent`, `acid_days_remaining`, `acid_last_refill` |
| Usage | `acid_used_today` (mL), `acid_avg_daily` (mL/day) |

> [!NOTE]
> The raw `0x0259` counter is already in millilitres on firmware 2.7 and newer (raw `756` shows as `Dosing Pump: 756 ml today` on the panel), so no pump rate or conversion is involved. The counter resets at the controller's daily rollover, and usage between refreshes that straddles the rollover is not seen, so it can undercount slightly in on-demand mode. When acid usage is very low, `acid_days_remaining` can read as an unrealistically large number.

## Services

All services are under the `astralpool_halo_cloud` domain and target one Halo device via `device_id` (if you only have one Halo, it is resolved automatically). In persistent mode they require an active cloud session; in on-demand mode they open one.

| Service | Purpose | Key fields |
| --- | --- | --- |
| `write_equipment_timer` | Configure one equipment timer slot (8 slots per season). | `season` (Winter/Summer), `slot_index` (0–7), `enabled`, `start_hour`/`start_min`, `start_mode` (Normal/Dusk/Dawn), `stop_hour`/`stop_min`, `stop_mode`, `equipment` (multi-select: PoolSpa, FilterPump, Heater, Outlet1–4, Valve1–4, Relay1–2), `pump_speed` (Low/Medium/High) |
| `write_lighting_timer` | Configure one lighting timer slot (2 slots per season). | `season`, `slot_index` (0–1), `enabled`, `start_hour`/`start_min`, `start_mode`, `stop_hour`/`stop_min`, `stop_mode`, `zones` (list of zero-based zone indices 0–3) |
| `write_heat_demand` | Configure the heater-demand window. All fields optional; omitted ones keep the last known value. | `enabled`, `window_enabled`, `start_hour`/`start_minute`, `stop_hour`/`stop_minute`, `activated` |
| `set_light_colour` | Set a light zone's colour/effect (colour-capable models only). An invalid name returns the valid options for your light model. | `colour` (model-specific name, e.g. "Blue", "Disco"), `zone` (0–3) |
| `synchronise_light_colour` | Sync all zones to the given zone's colour. | `zone` (0–3) |

The bundled timer card calls `write_equipment_timer`, `write_lighting_timer`, and `write_heat_demand` for you.

## Bundled Lovelace Cards

Two custom Lovelace cards ship with the integration:

- `custom:halo-timer-card`: staged editor with mode tabs for **Equipment timers** (8 slots per season), **Lighting timers** (2 slots per season), and the **Heat-demand window**.
- `custom:halo-schedule-view`: read-only timeline view of active equipment runs.

The integration serves the card modules at these paths:

```yaml
resources:
  - url: /astralpool_halo_cloud/halo-timer-card.js
    type: module
  - url: /astralpool_halo_cloud/halo-schedule-view.js
    type: module
```

Example cards:

```yaml
type: custom:halo-timer-card
entity: sensor.halo_<SERIAL>_equipment_timer_summary
device_id: <HA_DEVICE_ID>
name: Pool Equipment Timers
```

```yaml
type: custom:halo-schedule-view
entity: sensor.halo_<SERIAL>_equipment_timer_summary
name: Pool Schedule
```

Notes for wiring:

- `entity` should point at the `equipment_timer_summary` sensor for the Halo device.
- `device_id` is recommended on `halo-timer-card` so service calls target the correct chlorinator when more than one Halo device exists.
- Use `button.halo_<SERIAL>_refresh_timer_config` after changing timers if you want an immediate readback sweep.
- The timer card's mode tabs cover equipment timers, lighting timers, and the heat-demand window. `halo-schedule-view` visualises equipment runs only.

## Recommended Dashboard

This is a small Lovelace entities card for normal monitoring and careful manual control. Replace `halo_<SERIAL>` with your actual device prefix.

```yaml
type: entities
title: Pool
show_header_toggle: false
entities:
  - entity: binary_sensor.halo_<SERIAL>_cloud_connected
    name: Cloud connected
  - entity: switch.halo_<SERIAL>_stay_connected
    name: Stay connected
  - entity: sensor.halo_<SERIAL>_info_message
    name: Info
  - entity: sensor.halo_<SERIAL>_error_message
    name: Error
  - type: divider
  - entity: select.halo_<SERIAL>_system_mode
    name: System mode
  - entity: sensor.halo_<SERIAL>_system_mode
    name: Mode readback
  - entity: select.halo_<SERIAL>_manual_pump_speed
    name: Manual pump speed
  - entity: sensor.halo_<SERIAL>_pump_speed
    name: Current operating speed
  - type: divider
  - entity: sensor.halo_<SERIAL>_water_temperature
    name: Water temperature
  - entity: sensor.halo_<SERIAL>_ph
    name: pH
  - entity: number.halo_<SERIAL>_ph_setpoint
    name: pH setpoint
  - entity: sensor.halo_<SERIAL>_orp_measurement
    name: ORP
  - entity: number.halo_<SERIAL>_orp_setpoint
    name: ORP setpoint
  - type: divider
  - entity: select.halo_<SERIAL>_heater_mode_control
    name: Heater mode
  - entity: number.halo_<SERIAL>_heater_setpoint_control
    name: Heater setpoint
  - entity: binary_sensor.halo_<SERIAL>_heater_on
    name: Heater on
  - entity: sensor.halo_<SERIAL>_heater_water_temperature
    name: Heater water temperature
  - type: divider
  - entity: number.halo_<SERIAL>_cloud_pause_duration
    name: Cloud pause duration
  - entity: button.halo_<SERIAL>_pause_cloud_connection
    name: Pause cloud connection
  - entity: button.halo_<SERIAL>_resume_cloud_connection
    name: Resume cloud connection
```

> [!NOTE]
> Some controls may be unavailable until the integration has received the first live payload and the controller has reported the relevant capability.

## Firmware Compatibility

**Read this before installing.** **The minimum supported firmware is Halo Chlor `2.7`.** This fork reads the controller's daily acid dosing counter as millilitres, which is how firmware 2.7 and newer report it, and has no handling for older firmware. Check the version in the Firmware Version sensor, or in `buildinfo.pbver` from the cloud connect response.

On **firmware `2.7` and newer, BLE onboarding cannot complete,** so this fork does not include it. This is not a bug in this integration and it cannot be fixed here. On newer firmware AstralPool moved the pairing-key computation to their cloud and gated it behind mobile app attestation (Google Play Integrity / Apple App Attest). The controller will only accept a pairing key issued by AstralPool's server, and the server only issues one to a genuine, unmodified copy of the official app running on a non-rooted device. A third-party client has no way to produce a valid attestation token, so pairing times out after the session-key read with no error.

The reverse-engineering behind this is documented, with source-level evidence, by the community in [issue #1](https://github.com/robmarkoski/pychlorinator-cloud/issues/1). Credit to [@davidbell81](https://github.com/davidbell81) for the analysis.

| Firmware | Supported by this fork | Notes |
| --- | --- | --- |
| `2.6` and earlier | No | Not supported. BLE onboarding used to work on some of these, but that code is removed. |
| `2.7` and newer | **Yes (minimum)** | BLE pairing is blocked by the server-side attestation wall, so you enter the cloud credentials instead. |

### Getting your cloud credentials

Setup needs three values from your controller: its serial number, a generated username, and a generated device password. You read them from the official Halo Chlor Go app (below) and type them into the config flow. The integration never pairs over Bluetooth.

If this integration was already set up on an earlier version, including by BLE pairing, the stored credentials keep working after BLE onboarding was removed.

#### Extracting the credentials from the official app

Older builds of the official **Halo Chlor Go** Android app print the cloud credentials to the Android log on launch. Community reports say build `1.5.5` does this and that `2.0.1` does not. The credentials come from your own controller and your own phone.

You need an Android phone with the app already paired to the chlorinator, and a computer with `adb` (Android Platform Tools) and USB debugging enabled on the phone.

1. Connect the phone by USB and authorise the debugging prompt.
2. Confirm the phone is visible:

   ```bash
   adb devices
   ```

3. Tail the app's log output (the app writes the line to the `mono-stdout` tag):

   ```bash
   adb logcat -s mono-stdout
   ```

4. Force-stop and re-launch the Halo Chlor Go app. On launch it prints a line like:

   ```text
   Credentials Message: {"users":[{"sn":"xxxxxxx","username":"xxx-xxx","password":"<64 characters>"}]}
   ```

5. Copy the `sn`, `username` and `password` values.

> [!WARNING]
> These credentials are bearer secrets. Anyone holding them can control the chlorinator through the cloud. Do not share them, commit them, or paste them into chat, issues or screenshots.

Then follow [Integration Setup](#integration-setup) and enter them in the config flow.

The cloud allows one concurrent connection per chlorinator. If the official app is connected while Home Assistant is, one of them gets disconnected. Use the **Stay Connected** switch (off) for [on-demand connection](#on-demand-connection), or the **Pause cloud connection** button or select, to free the controller for the phone.

Credit to [@davidbell81](https://github.com/davidbell81) for the original manual-credential work this section is based on.

### On-demand connection

By default the integration holds one cloud session open permanently. The cloud allows only one session per chlorinator, so when both Home Assistant and the official app are connected, one of the two sessions is dropped.

**On-demand mode** avoids this. Home Assistant connects only when it has something to do, then releases the chlorinator so the vendor app can use it.

Enable it under **Settings → Devices & Services → AstralPool Halo Cloud → Configure**:

| Option | Default | Meaning |
| --- | --- | --- |
| Connection mode | Persistent | `On demand` connects only to send a command or refresh state. This is the starting mode; the **Stay Connected** switch (below) changes it at any time. Applies immediately, no reload. |
| Idle time before disconnecting | 60 s | How long the session lingers after its last use, so a burst of commands shares one session. Sessions are never closed in under 30 s. |
| Refresh interval | 30 min | How often a short session is opened to refresh state. `0` disables scheduled refreshes. |
| Default pause length | 15 min | Used by the Pause cloud connection button. |

#### Stay Connected switch

The integration adds a **Stay Connected** switch to the chlorinator device, so you can change modes from a dashboard or an automation:

- **On**: keep one cloud session open and reconnect if it drops (the original behaviour). Live state, but the vendor app is locked out.
- **Off**: on-demand. The controller is released after the idle time, and commands and refreshes open a short session when needed.

Flipping the switch takes effect straight away and is remembered across restarts. Turning it **off** while connected releases the controller after the idle time; turning it **on** connects immediately. For example, turn it off before you open the vendor app, or run an automation that turns it on overnight.

How on-demand behaves:

- Selects, numbers, buttons and services open a session when used, wait for fresh state so setpoint writes see current values, send the command, and release the chlorinator after the idle time.
- Control entities stay available while no session is open; only an explicit pause makes them unavailable.
- If the chlorinator is busy (for example the vendor app is connected), a command retries a few times and then fails with a clear error instead of fighting the app. Authentication and rate-limit errors fail immediately without retrying.
- State is refreshed at startup, then on the refresh interval and whenever a command runs. Changes made from the vendor app or the controller's own panel appear at the next refresh. `homeassistant.update_entity` on any Halo entity forces a refresh.
- The background reconnect loop, cooldown ladder and "cloud unreachable" notification are not used in this mode.

Caveats:

- This mode is new and has not been verified against a real chlorinator. The coordinator documents that the relay penalises reconnect churn after *server-initiated* disconnects; whether frequent *client-initiated* disconnects have the same effect is not established. If you see `chlorinator_unavailable` after enabling it, raise the idle time or the refresh interval.
- Each command pays for a connection handshake, typically a few seconds on top of the first-data wait.
- The acid reservoir estimate relies on periodic reads while connected. It will track dosing less closely at a long refresh interval.
- Binary sensors and diagnostics that report the connection state will show it as disconnected most of the time.

## Installation

### Prerequisites

- Home Assistant Core `2026.11.0` or newer (the version `hacs.json` declares). Home Assistant 2026.11 itself requires Python 3.14.2 or newer.
- HACS installed.
- A Halo controller running **firmware `2.7` or newer**, already registered and working in the official AstralPool app.
- Its cloud credentials (serial number, username and password). No Bluetooth adapter is needed.
- Willingness to stop the vendor app and any other BLE/cloud integrations while setting this up.

### Credential Model

This integration does **not** use your AstralPool app account email and password. It needs three values from the controller: its serial number, a username, and a generated device password.

You read them from the official Android app (see [Extracting the credentials from the official app](#extracting-the-credentials-from-the-official-app)) and enter them in the config flow. They are checked by logging in to the cloud before the entry is created, stored in the Home Assistant config entry, and used for the cloud WebSocket from then on.

### HACS Install

1. Open **HACS** in Home Assistant.
2. Open the HACS settings menu and choose **Custom repositories**.
3. Add this repository:

   ```text
   https://github.com/ps-jay/halo-chlor-cloud
   ```

4. Set the repository type to **Integration**.
5. Search HACS integrations for **AstralPool Halo Cloud**.
6. Install it.
7. Restart Home Assistant before adding or reloading the integration.

### Integration Setup

1. Get your serial number, username and password (see [Extracting the credentials from the official app](#extracting-the-credentials-from-the-official-app)).
2. In Home Assistant, go to **Settings → Devices & Services**.
3. Choose **Add Integration** and search for **AstralPool Halo Cloud**.
4. Paste the serial number, username and password. Home Assistant checks them by logging in to the cloud with them and then disconnecting, so **close the Halo Chlor Go app first**: the chlorinator allows only one cloud session at a time. If the login fails, the form tells you why (see the troubleshooting table below) and keeps what you typed.
5. Choose the Home Assistant device name and optional area.
6. Home Assistant creates the entities and opens the cloud session.

Afterwards, open **Configure** on the integration if you want [on-demand connection](#on-demand-connection).

### Verification

After setup:

- `binary_sensor.<device>_cloud_connected` should turn on when the cloud session is active. In on-demand mode it is off between sessions, which is expected.
- `sensor.<device>_last_update` should populate after live data arrives.
- `sensor.<device>_info_message` should become something other than `unknown` once the first state payload is parsed.
- Core chemistry and temperature sensors should populate if the controller is reporting those values.
- In persistent mode, write controls stay unavailable until the cloud session is connected and the needed readbacks are known. In on-demand mode they stay available and open a session when used.

### Common Install Pitfalls

| Symptom | Likely cause | What to try |
| --- | --- | --- |
| `AstralPool Halo Cloud unreachable` notification appears, sessions die after 5 to 30 seconds, controls go unavailable | The AstralPool cloud relay (`*.connectmypool.com.au`) is degraded, or the controller's cloud bridge is stuck | First check whether it is a server problem: open the official **AstralPool Halo Chlor** app and try to connect. If the official app also cannot hold a connection (or only Bluetooth works), the cloud relay or the controller bridge is unhealthy. The integration keeps retrying with backoff. If this goes on for a while and the official app also fails, the controller's cloud bridge has likely got stuck in an "unavailable" state that does **not** clear by itself. Turn the controller off at the mains, wait about 30 seconds, then turn it back on. See the power-cycle warning below. |
| Cloud connection fails or disconnects | Vendor app or another integration owns the cloud session | Close the vendor app. Stop any BLE/cloud integration using the same controller. |
| Setup says the username or password was rejected (`invalid_auth`) | The cloud does not accept that username and password for this serial number | Read them again from the app, and check the password is the full 64 characters. Re-pairing in the app can change them. |
| Setup says the chlorinator is in use (`busy`) | The Halo Chlor Go app, or another client, holds the single cloud session | Close the app and try again. |
| Setup says it could not reach the chlorinator (`cannot_connect`) | Wrong serial number, or the chlorinator is offline | Check the serial number and that the chlorinator is online in the app. |
| Setup says the cloud is limiting attempts (`rate_limited`) | Too many recent connection attempts | Wait a few minutes and try again. |
| A **Re-authentication** prompt appears for the integration | The cloud stopped accepting the saved username or password, for example after re-pairing in the app | Open the prompt and enter the current username and password. The integration stops retrying until you do. |
| Entities stay `unknown` | No first live payload yet, or cloud session churn | Wait briefly, then check Home Assistant logs for connect, busy, auth, or timeout errors. |

## Local Mode

This Home Assistant integration is cloud-first. It does not use Bluetooth: earlier versions used BLE for onboarding only, and that code was removed.

The Python package contains lower-level local/LAN DTLS client code that can derive a local session key from the four-character access code. That code is not exposed as a normal Home Assistant mode, is not presented as a supported LAN runtime here, and should be treated as experimental library plumbing.

## Operational Warnings

> [!WARNING]
> **Do not run the vendor app and Home Assistant at the same time unless you expect disconnects.**
>
> The cloud service appears to allow very limited simultaneous access. If the vendor app is open, this integration may be disconnected or may be unable to reconnect. Turning the **Stay Connected** switch off (on-demand mode) holds the session only while Home Assistant is working, which leaves the app free the rest of the time.

> [!WARNING]
> **Do not run a BLE integration and this cloud integration against the same chlorinator at the same time.**
>
> Pick one control path. Running both can cause cloud disconnects, BLE pairing failures, stale state, and unpredictable controller behavior.

> [!WARNING]
> **If it stops connecting, power-cycle the controller.**
>
> The controller allows one cloud session at a time, and its cloud bridge can get stuck in an "unavailable" state after too many rapid reconnects or after fighting the vendor app for the slot. When that happens, sessions drop after a few seconds or the relay refuses to connect at all, and it does not recover on its own. Turn the controller off at the mains, wait about 30 seconds, then turn it back on. That clears it.
>
> While it is stuck, do not keep forcing reconnects and do not run the vendor app at the same time, as both make it worse. Use the Pause Cloud Connection button to back off until you can power-cycle.

> [!CAUTION]
> Pool equipment can affect water chemistry and hardware. Keep the vendor app, the physical controller, and direct water testing as ground truth. Dosing controls in Home Assistant are not a substitute for water testing.

## Planned Features

No promises and no timeline. These are the main known gaps:

- Entity relevance smarts. Hide acid entities when the controller has no dosing hardware (`dosing_capable`), disable manual pump/mode controls while AI mode is active, and hide unconnected equipment (unenabled valves/GPOs) from the timer card.
- Discover real equipment during setup. Generate named entities for the valves/GPOs/relays that are actually connected (using the controller's custom names) and support assigning them to rooms/areas.
- FlexSettings (`0x006B`). The controller sends salt/mineral mode, a mineral-replace reminder date, and — on this firmware — an acid pump flow rate and daily acid dose limit (as float fields). Decoding the newer float layout is pending deeper firmware analysis.
- Event/fault log (`0x025B`) as a "recent alerts" sensor.
- Heater cooldown countdown sensor (`0x0450`), solar config/control (`0x04B1`), and other unextracted characteristics (equipment config v2, device profile, firmware update entity).
- Pump speed and system mode write reliability. There is a known revert issue being investigated.
- Local-mode / direct-controller bypass. Currently the integration is cloud-only via AstralPool's relay. A direct-WiFi or LAN-discovery path would survive cloud outages but is not implemented.
- Optional logical child devices for pump, lights, valves, and other accessory groups, using Home Assistant `via_device` for better area targeting and dashboards.
- Confirm on-demand connection against a real chlorinator, including whether frequent client-initiated disconnects affect the cloud relay.
- An end-to-end test against a fake Halo cloud server. The tests fake the network client, so the real WebSocket client and protocol handling are only covered by the parser tests.
- Broader hardware matrix testing. This has only been tested on one controller so far.
- HACS default repository inclusion. For now it must be added as a custom repository.

## Troubleshooting and Bug Reports

Open an issue at:

```text
https://github.com/ps-jay/halo-chlor-cloud/issues
```

If a problem also exists upstream, it can be reported to the [upstream project](https://github.com/robmarkoski/pychlorinator-cloud/issues) as well.

Include:

- Home Assistant Core version.
- Integration version.
- Whether **Stay Connected** was on (persistent) or off (on-demand).
- Controller firmware if you can see it.
- Which install path you used: HACS custom repository, manual copy, or development checkout.
- Whether the vendor app, a BLE integration, or another cloud client was connected at the same time.
- Sanitised Home Assistant logs around setup, connect, disconnect, or write failures.

Do not include:

- AstralPool account credentials.
- Generated device passwords.
- Full serial numbers if you are not comfortable sharing them publicly.
- Raw logs containing tokens, passwords, or private network details.

## Contributing

Contributions are welcome, but this project needs careful testing more than broad feature churn.

Good issues and pull requests include:

- Clear reproduction steps.
- Exact entity names and states.
- Sanitised logs.
- Firmware/controller details where available.
- Confirmation that no vendor app or BLE integration was connected during the test, unless contention is the issue being reported.

Please keep safety-critical or dosing-related changes conservative.

### Running the tests

The tests run against **real Home Assistant**, using the official `pytest-homeassistant` package. Only the network client (`HaloWebSocketClient`) is faked, so config flows, config entries, the entity and device registries, services and storage are all the real thing. The package's version is the Home Assistant version it installs.

CI runs them on two versions: the declared minimum, `2026.11.0` (`requirements-test.txt`, which must equal `homeassistant` in `hacs.json`), and the latest release (`requirements-test-latest.txt`). The minimum leg also pins `websockets` to the manifest floor, so that floor is exercised too.

```bash
python -m pip install -r requirements-test.txt    # or requirements-test-latest.txt
python -m pytest
```

It needs Python 3.14.2 or newer, which Home Assistant 2026.11 requires. Installing Home Assistant takes about a minute and the tests then take under a minute (measured locally). `pytest.ini` disables the `respx` plugin, because Home Assistant 2026.11 aliases `httpx` on import and `respx` imports it first.

The Validate workflow runs the tests on both versions, a lint job, a type-check job, a compile check, `hassfest` and the HACS validator on every pull request.

The lint job runs `yamllint --strict` with the default rules (every YAML file starts with `---`), `actionlint` on the workflows, and `ruff` for Python: `ruff check` for linting and `ruff format` for formatting, at a line length of 140. The rules are chosen explicitly in `pyproject.toml`. To run it locally:

```bash
python -m pip install -r requirements-lint.txt
yamllint --strict .
actionlint
ruff check .
ruff format --check --diff .   # drop --check --diff to apply the formatting
```

The `mypy` job type-checks `custom_components` in `--strict` mode, the Home Assistant core standard, against the real Home Assistant types of both the minimum and the latest version, like the tests. mypy is pinned in `requirements-mypy.txt` and configured in `pyproject.toml`. Home Assistant installs `probatio` as `voluptuous` when it starts, which mypy cannot see, so `typings/voluptuous` makes the two resolve to the same thing. To run it locally:

```bash
python -m pip install -r requirements-test-latest.txt -r requirements-mypy.txt    # or requirements-test.txt
mypy
```

A `# type: ignore` must name the error it silences (`# type: ignore[assignment]`) and say why.

The formatting commits are listed in `.git-blame-ignore-revs`; run `git config blame.ignoreRevsFile .git-blame-ignore-revs` to have `git blame` skip them.

### Dependency updates

[Renovate](https://docs.renovatebot.com/) keeps the GitHub Actions and the pinned test and lint dependencies current. The `Renovate` workflow runs weekly (Thursday, 12:00 Melbourne time) and on demand, and is configured by `.github/renovate.jsonc`:

- Minor, patch and digest updates are grouped into one pull request and merged automatically once the Validate workflow passes.
- Major updates are grouped into a separate pull request and are never merged automatically.
- Home Assistant and its test package are updated together, in `requirements-test-latest.txt`. `requirements-test.txt` is the minimum-version test leg and is never updated by Renovate: it must equal the minimum Home Assistant in `hacs.json`, so it changes only when that does.
- The `requirements` in `manifest.json` (a lower bound for users), the minimum Home Assistant version in `hacs.json`, and the actions that follow a branch (`hassfest@master`, `hacs/action@main`) are deliberately left alone.

The workflow needs a repository secret named `RENOVATE_TOKEN`. The built-in `GITHUB_TOKEN` cannot be used, because it cannot trigger workflows or edit files under `.github/workflows`. Create a fine-grained personal access token limited to this repository, with read and write access to Contents, Issues, Pull requests and Workflows (and read access to Commit statuses and Metadata), and save it under **Settings → Secrets and variables → Actions**. The same secret is used by the `Version` workflow below to push the version commit onto pull request branches. Without it the Renovate workflow fails at its Renovate step, and the Version workflow fails when it checks out the branch, so pull requests would show a failing `Version` check and carry no version commit.

### Versions and releases

Versions are calendar versions, `YYYY.M.PATCH`, for example `2026.11.3`. The month has no leading zero, the first release of a month is `.1`, and each later release adds one. [`reecetech/version-increment`](https://github.com/reecetech/version-increment) works the next one out from the latest tag.

- **Every pull request** gets the next version committed into `manifest.json` on its branch by the `Version` workflow, as a commit named "Set the version to …". Do not edit the version by hand. The commit is pushed with `RENOVATE_TOKEN` rather than the workflow's own token, because a push made with the workflow token does not start other workflows, so Validate would never run on it. Pushing runs the workflow again, which finds the version already set and stops. Pull requests from forks are skipped, as they cannot be pushed to.
- **Renovate** is told to ignore the author of that commit (`gitIgnoredAuthors`). Otherwise it would treat its branch as edited by someone else and stop updating the pull request.
- **Every merge to `main`** is released by the `Release` workflow, so docs and CI-only changes are released too. It checks that `manifest.json` holds the version it would tag, then tags that version and creates a GitHub release with notes generated from the merged pull requests. HACS installs from these releases. A re-run of a release that already exists is skipped, not failed.
- If `Release` fails with "manifest.json says X but the next release is Y", `main` changed without a version commit, or another pull request was released first. Update the pull request branch, so the Version workflow runs again, and re-run.
- `CHANGELOG.md` stays hand-written. The release notes are separate and generated.

`version-increment` adds a `-pre.<sha>` suffix to its version on any run that is not a push to the release branch. It decides that from `GITHUB_REF`, which on `pull_request` events is `refs/pull/<number>/merge`, so setting its `release_branch` input to the pull request's own branch does not remove the suffix there (it does for a `push` to that branch). The `Version` workflow runs on `pull_request`, so `.github/scripts/set_manifest_version.py` drops the suffix, and the manifest always holds the plain version that will be released.

## Acknowledgements

This project builds on the open-source Halo BLE ecosystem, especially the parser concepts and terminology established by earlier `pychlorinator` and Home Assistant BLE integration work. That prior work made the cloud packet mapping much easier to validate.

This repository is a fork of [robmarkoski/pychlorinator-cloud](https://github.com/robmarkoski/pychlorinator-cloud). Thanks to Rob Markoski for the original integration, to [@davidbell81](https://github.com/davidbell81) for the firmware 2.7 analysis and the manual-credential approach, and to trevvv123 for the acid dosing units fix.

It also depends on Home Assistant and HACS for the integration and distribution model.

## License

This project is licensed under the [MIT License](LICENSE). The licence keeps the original copyright of Rob M, the author of the upstream project this repository is forked from, alongside the copyright of this fork's maintainer.

## Final Warning

> [!CAUTION]
> **Stop before installing this. This is work in progress, pre-release software.**
>
> This integration may break at any time. There is no stability promise, no warranty, and no vendor support path.
>
> **This fork requires Halo Chlor firmware `2.7` or newer.** Older firmware is not supported. Controller variants, regions, and accessory combinations are untested.
>
> **If your firmware allows it, a BLE-based integration is the better choice.** The cloud path is contended, brittle, depends on internet access, and depends on Astral's servers. Firmware `2.7` and newer blocks third-party BLE pairing, so the cloud is the only route there.
>
> **DO NOT run this integration and a BLE integration against the same chlorinator at the same time. Pick one.** Running both can cause cloud disconnects, BLE pairing failures, and unpredictable controller state.
>
> This project is unofficial, reverse-engineered, not affiliated with AstralPool, Astral, Fluidra, or Astral Labs, and may stop working whenever the vendor backend changes.
