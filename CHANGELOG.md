# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Light Colour select.** Choose the pool light's colour or effect from Home Assistant, using the same write as the `set_light_colour` service. The options are those of the light model the controller reports, and it is unavailable until the model is known and for a single-colour light. On an SLX/FLX the current colour is read straight from the number the controller reports, which matches the number used to set it: all 12 colours and effects were set one at a time on a real unit, each looked right, and each read back as 0 to 11. So it is right after a restart and after a change in the vendor app. Other light models are unchecked, and may number colours differently from how they are set. For those the select learns each colour's reported number the first time it is set from here, and reads unknown for a colour not yet seen. The controller's own number is in the `controller_colour_code` attribute.
- **Pool Light.** A light entity that is only on or off. Turning it on sets the light mode to `On` and turning it off sets `Off`, so it never chooses `Auto`; the Light Mode select still does. It shows whether the light is lit (the controller's zone 1 on/off), with the mode in a `light_mode` attribute.
- **Pool/Spa select.** Switch between pool and spa from Home Assistant. It sends the same action the Halo Chlor app does (`select_pool` is action 7, `select_spa` is action 8), re-reads the controller's state afterwards, and shows what the controller reports, from the same bit as the Spa Selected sensor. It is unavailable until the controller has reported its state, so it never shows a default "Pool". Like the app, it only changes while the system mode is On (in Auto the controller chooses); in any other mode it refuses with a message and the current value stays visible. The select existed in upstream 0.2.2 and was dropped in 0.2.3 with its README noting it had not been validated on hardware; this one is marked experimental until it has been.
- **Automatic versions and releases.** Calendar versions (`YYYY.M.PATCH`) from `reecetech/version-increment`. A `Version` workflow commits the next version into `manifest.json` on every pull request (using `RENOVATE_TOKEN`, so Validate still runs on that commit), and a `Release` workflow tags and releases it with generated release notes on every merge to `main`. Renovate ignores the version commit's author so its own pull requests keep updating. `manifest.json`'s version was stuck at `0.3.0-beta.3`; it now always matches the release.
- **Re-authentication.** When the cloud rejects the stored credentials, the integration asks Home Assistant to start a re-authentication flow (once), which prompts for a new username and password, checks them by logging in, and reloads the entry. Until then it stops connecting: it used to retry every 15 minutes with the same rejected credentials, indefinitely.
- On-demand connection mode (Configure → Connection mode). The integration connects to the cloud only to send a command or run a scheduled refresh, then releases the chlorinator after a configurable idle time, so the vendor app is no longer locked out. New options: idle disconnect time and refresh interval; the pause length is now editable too. A new **Stay Connected** switch flips between persistent and on-demand at runtime without reloading; the choice is remembered across restarts. Persistent mode remains the default and is unchanged.
- Manual credential entry is offered on the first config-flow screen, for firmware 2.7+ where BLE onboarding is blocked, with README steps for extracting the credentials from the official Android app. Based on davidbell81's work in #2.
- Manifest `categories` set to `water.pools_spas`, which clears the HACS validation warning and lists the integration under Pools and spas.
- Tests that run against real Home Assistant (`tests/`, `python -m pytest`) using the official `pytest-homeassistant` package, with only the network client faked. The `tests` job in the Validate workflow runs them on the minimum Home Assistant (2026.11.0) and the latest release. They cover config and options flows through the real flow manager, setup and unload, the generated entity IDs and counts, the Stay Connected switch, the five services, the coordinator's cloud sessions, the acid tracker, the payload parser, the manifest and strings, and the README's links, entity IDs and entity counts. The earlier tests, which stubbed Home Assistant, are removed.
- Renovate for GitHub Actions and the pinned test dependencies: a weekly `Renovate` workflow and `.github/renovate.jsonc`. Non-major updates are grouped and merged once CI passes; major updates are grouped and left for review. Needs a `RENOVATE_TOKEN` repository secret. Test dependencies in `requirements-test.txt` are now pinned exactly so Renovate can update them.
- A `lint` job in the Validate workflow running `yamllint --strict` (default rules) and `actionlint`, with the linters pinned in `requirements-lint.txt`. `services.yaml` now starts with `---` and its one long line is folded, so it passes; the parsed content is unchanged.
- mypy in `--strict` mode, run by a new `mypy` job in the Validate workflow against the real Home Assistant types of both the minimum (2026.11.0) and the latest version, with mypy pinned in `requirements-mypy.txt` so Renovate keeps it current. Fixing what it found changes no behaviour: the annotations are corrected, `write_setpoints` and `write_heat_demand` keep each value's own type instead of widening it, `build_setpoint_command` spells out its keyword arguments instead of taking `**kwargs`, the acid-dosing select resolves its hold time before opening the session, and the average-daily-acid sensor reads the estimate once instead of twice.
- Ruff for linting and formatting (`pyproject.toml`: Python 3.14, line length 140, an explicit rule set), run by the `lint` job. The code is reformatted and the safe lint fixes applied, with no behaviour change: the syntax tree of every reformatted file is identical. The BLE files are excluded until BLE support is removed. `.git-blame-ignore-revs` hides the mechanical commits from `git blame`.
- **Cloud Connection State and Cloud Last Session Duration sensors.** Diagnostic sensors for the cloud session itself. The state is the coordinator's (`idle`, `connecting`, `connected`, `disconnected`, `paused` or `shutting_down`), and the duration is how long the last session lasted, in minutes, so the history shows how often the cloud ends a session and how long they last. Unlike the chlorinator's sensors, they stay available while the cloud is disconnected.

### Changed

- **A server disconnect is no longer logged as a warning.** The cloud ends sessions on its own schedule, about every 20 minutes, and the integration reconnects quietly, so `Fatal session event (server_disconnect)` was a warning on every one. It is now logged at info. A dropped keepalive, a receive timeout and a `dataexchangeerror` are still warnings, as is the warning that the cloud keeps disconnecting.
- **The Manual Pump Speed select has an `Off` option.** The touchscreen shows no pump speed while the system is off, so the select now reads `Off` then, instead of the stored speed, and choosing `Off` turns the system off, as System Mode's `Off` does. Choosing `Low`, `Medium` or `High` still puts the system in On at that speed. In Auto the pump runs at whatever AI mode or the timer picks, which none of the options describe, so the select reads unknown (it stays available, so a choice can still be made). It used to show the stored speed in both. An automation that reads this select's state to learn the stored speed while the system is off or in Auto will now see `Off` or `unknown`.
- Setting the light mode, and a light colour, now re-reads the light's state from the controller afterwards, so the Pool Light and Light Mode show the result instead of the value that was asked for.
- The README warning now says this is a cut-down fork without Halo Hub or Halo Xpand support, and points to the original integration. The copy of the warning repeated at the bottom of the README is removed, and so is the "Operational Warnings" caution about dosing controls, which no longer exist. A new README section, "Equipment attached to the Halo Chlor", explains that the valve, heater, solar and relay readings come from whatever is attached to the controller, which on the author's unit is a Viron Connect 10 that the Halo reads some values from, such as valve positions.

### Removed

- **Restoring the last manual pump speed after a restart** (added in 2026.11.19). It was built on the assumption that the controller does not report the speed it is running, which is not so: `0x00CA` does, and it is read in On mode with the pump running (see Fixed). The stored speed is now only a fallback, so restoring it is unnecessary and carried a staleness risk. The Manual Pump Speed (diagnostic) sensor is no longer restored on startup.
- **Bundled Lovelace card.** `halo-schedule-view`, `frontend.py` and the `www` folder are removed, and the integration no longer registers a static path or depends on `http` (`after_dependencies` is gone from `manifest.json`). If you added `/astralpool_halo_cloud/halo-schedule-view.js` as a dashboard resource, remove it. The timer sensors it read are unchanged.
- **Jets and blades.** The Blade Mode and Jets Mode selects, the client's `set_blade_mode`, `set_jets_mode` and `set_equipment_mode`, and the `0x00C9` equipment-mode read and parser behind them are removed. The two selects are deleted from the entity registry on the next start. The light select and light services stay.
- **GPO support.** The four GPO name sensors (`gpo1_name` to `gpo4_name`), the `0x0514` GPO setup and `0x0519` GPO custom-name reads, and the vendor GPO name list are removed, and the controller is no longer asked for them at connect. The four sensors are deleted from the entity registry on the next start. Equipment timers still read their slots, but an outlet in a slot now shows as `Outlet1` to `Outlet4` instead of its name. Valve and relay names are unchanged.
- **Timer writes.** The `write_equipment_timer` and `write_lighting_timer` services, the Timer Season select, the bundled `halo-timer-card` Lovelace card, and the client methods and payload builders behind them are removed. The Timer Season select is deleted from the entity registry on the next start; the Timer Season sensor, which shares its key, stays. Timer slots are still read, and `halo-schedule-view` and the Refresh Timer Config button still work. If you added `/astralpool_halo_cloud/halo-timer-card.js` as a dashboard resource, remove it.
- **Heat demand.** The `write_heat_demand` service, the Heat Demand Schedule sensor, the Heat Demand Enabled, Window Enabled and Activated binary sensors, and the `0x0451` read and write are removed. The four entities are deleted from the entity registry on the next start. The controller is no longer asked for `0x0451` at connect.
- **Maintenance programs.** The Abort Maintenance Task and Sanitise Until Tomorrow buttons, the Filter For Period and Sanitise For Period selects, and the client methods behind them are removed. The removed entities are deleted from the entity registry on the next start. The Filter/Sanitise Remaining sensor is read-only and stays.
- **Acid dosing hold.** The Acid Dosing Hold select (resume, hold for a period, off indefinitely), the client's `enable_acid_dosing` and `disable_acid_dosing`, and the dosing state they tracked are removed. The select is deleted from the entity registry on the next start. The read-only Acid Dosing Hold Remaining sensor stays, so a hold set from the vendor app still shows.
- **Acid reservoir tracking.** The estimate of remaining acid is removed: the Acid Bottle Size number, the Log Acid Refill button, the six sensors (remaining, remaining percent, days remaining, last refill, used today, average daily use), and `acid.py`. The entities are deleted from the entity registry on the next start. The saved estimate in `.storage/astralpool_halo_cloud_acid_*` is no longer read and can be deleted. The controller's daily dosing counter (`acid_dosing_ml_today`) is still parsed and kept fresh by the existing 10-minute re-read of `0x0259`, but no entity shows it.
- **Heater writes.** The Heater Mode Control select, the Heater Setpoint Control number, and the client's `set_heater_on`, `set_heater_off` and heater setpoint methods are removed. Both entities are deleted from the entity registry on the next start. The read-only heater sensors stay, and so does the heat-demand schedule, including the `write_heat_demand` service the timer card uses.
- **pH and ORP setpoint writes.** The pH Setpoint and ORP Setpoint numbers, the client's `write_setpoints`, `set_ph_setpoint` and `set_orp_setpoint`, `setpoints.py` (the bounds, validation and the `0x0066` write packet), and the number platform's shared setpoint entity class, which nothing else uses now, are removed. Both numbers are deleted from the entity registry on the next start. The pH, ORP, acid and chlorine setpoint sensors stay, so the controller's setpoints are still read.
- **BLE onboarding.** Firmware 2.7 and newer blocks third-party BLE pairing, so that path could never complete. The config flow now starts at the credentials form (the setup method menu is gone), and `pairing.py`, `ble_advertisement.py`, the manifest's Bluetooth discovery matcher and `bluetooth_adapters` dependency, the BLE strings and the post-pairing settle delay are removed. Entries created by BLE pairing keep working: they only ever needed the cloud credentials. Firmware before 2.7 was already unsupported.

### Fixed

- **The Zone Active Source sensors no longer reject an `on` state.** When a zone's mode is set to `Off` while its light is still lit, the mode appears to reach Home Assistant about a second before the output goes out (seen in recorded history), and the sensor worked out `on`, which was not one of its options, so Home Assistant refused the state and the sensor stayed on its previous value until the output followed. `on` is now one of the four sensors' options.
- **The live pump speed is now read from the controller whenever the system is On and the pump is running.** The controller reports the speed it is running in `0x00CA`, and the integration was already reading it, but it only used it while a timer profile was active. With the system On and no profile running (active slot 0) the Pump Speed sensor and the Manual Pump Speed select had no speed, even though `0x00CA` said Medium and the pump drew Medium power (about 410 W on the unit tested; Low about 160 W, High about 1000 W) for the next hour. It matched the pump's power draw in every window checked, with and without a timer profile. It is not used while the system is off or stopping: it keeps its last value, and read High for a moment as the system was switched Off.
- **A one-second message no longer sets the manual speed to Low.** After a Medium write from cold, the controller reported `LowSpeedNoChlorinating` for about a second while the pump ran at Medium. The integration wrote that into the manual speed as Low, so the select and the Pump Speed sensor read Low for the whole run. The message is no longer written into the manual speed, and it no longer overrides the live speed in On mode. With no live speed available it is still read as Low.
- **Spa Selected now follows pool/spa.** It read bit `0x0004` of the state packet, which never moved on firmware 2.7. The bit that does is bit `0x0001`, which the code had been reporting as **Chemistry Values Current**: it flipped within 1 to 2 seconds of every pool/spa change on the one unit tested, in both directions, from the touch screen, from the app's command, and from the unit's own schedule. Spa Selected and the new Pool/Spa select now read it, and Chemistry Values Current is removed (it was this bit under the wrong name; its entity is deleted from the registry on the next start). Observed on one controller on firmware 2.7.
- **The Manual Pump Speed select now shows the speed the pump is running in On mode.** It showed only the stored setting (`0x0324` sub 3), which can disagree with the pump: after switching from Auto to On it said Low for minutes while the pump ran on High (about 1.1 kW at the plug, against about 150 W on Low). In On mode, while the pump is running, it now shows the live speed from `0x00CA`, which followed every write and mode change on that unit. In Auto and Off it still shows the stored setting, since no manual speed is running. It no longer waits for the stored setting before becoming available in On mode.
- **The Manual Pump Speed select no longer goes unavailable when its speed is unknown.** The one reliable way the integration learns the manual speed is a speed written through it. The controller's own reports of it (`0x0324`) did not follow writes in testing. So after a restart or reload the speed is unknown until one is written. In On mode the select shows the speed the controller reports running, which comes from the timer profile, so when the profile ended with the pump still running there was no speed to show. The select was then unavailable until the next profile started (an hour on a real unit), with the mode On and the cloud connected. It is now available whenever a command can be sent, and reads "unknown" when it has no speed to show. Reported in #27.
- **Setup now checks the username and password.** The config flow only asked the cloud whether the serial number was online, which never sends the credentials, so any username and password was accepted and a wrong one only showed up as a warning in the log afterwards. It now logs in, then disconnects so the single cloud session is released, and reports `invalid_auth`, `busy`, `rate_limited` or `cannot_connect` on the form. A serial number that is already configured is refused before any login, and the form keeps what you typed so one wrong field does not mean retyping a 64-character password.
- The cloud connection manager is now a Home Assistant background task. It is an endless loop but was started as an ordinary task, which Home Assistant waits for at its startup and shutdown stages and in `async_block_till_done`, so it could stall them. Found by the new tests.
- The README's entity count is corrected to the real 162 (86 sensors, not 88).
- The manifest requirement is now `websockets>=15.0.1` (was `>=12.0`). The client calls `websockets.connect(additional_headers=...)`, which only exists from websockets 14, and Home Assistant 2026.7 itself requires 15.0.1, so no supported install was affected.
- Acid dosing is read in millilitres. On firmware 2.7 the `0x0259` counter already is millilitres (raw `756` is the panel's "Dosing Pump: 756 ml today"), but it was converted as if it were pump seconds, overstating or understating acid used and remaining. Based on trevvv123's work in robmarkoski/pychlorinator-cloud#5.

### Changed

- **Minimum Home Assistant raised from 2026.7.1 to 2026.11.0.** Installs on 2026.7 to 2026.10 are no longer supported. The tests now run against real Home Assistant, and the official `pytest-homeassistant` test package only exists from 2026.11. Python 3.14.2 is still the minimum (Home Assistant 2026.11 requires it).
- README reviewed against the code. Example entity IDs and the dashboard now use the IDs Home Assistant generates from entity names (they were built from keys, which do not match), the HACS URL, logo and issues link point at this repository, setup leads with manual credential entry, and the new switch, `wifi_rssi` and `dismiss_info_message` are documented.
- **Minimum firmware is now Halo Chlor 2.7.** Support for older firmware is removed: the firmware-version gate and the pump-seconds conversion for acid dosing are gone, and the acid pump dose rate is no longer an input. `acid_dosing_seconds_today` is renamed `acid_dosing_ml_today` (no entity keys change), and the stored `last_seconds_today` value still loads.
- Minimum Home Assistant raised from 2024.6.0 to 2026.7.1, and CI now runs on Python 3.14.2 (Home Assistant 2026.7 requires it). The old minimum was already inaccurate: the frontend card registration needs `async_register_static_paths` (Home Assistant 2024.7), and the options flow needs `OptionsFlow.config_entry`, which does not exist in 2024.6.0. Every Home Assistant import was checked against the 2026.7.0 and 2026.11.0 sources and no code changes were needed.
- Entity commands and services now go through `coordinator.async_session()`, which is a connected-check in persistent mode and opens a session in on-demand mode.
- Manifest `codeowners`, `documentation` and `issue_tracker` now point at this repository instead of upstream, and the LICENSE adds the fork maintainer's copyright line beside the original author's.

## [0.3.0-beta.3] - 2026-07-10

### Fixed

- Home Assistant `hassfest` validation. Services no longer use a device filter under `target` (recent `hassfest` disallows it); each service now takes an optional `device_id` device selector field instead, which resolves the same way and keeps the bundled cards working unchanged. The manifest now declares its `http` usage (the frontend card registration) in `after_dependencies`. No functional change for users.
- `translations/en.json` had a stale config-flow step description; synced with `strings.json`.

### Changed

- Restored the original banner logo in the README; the beta.2 badge artwork is retired.
- Repository cleanup: removed the branding workshop under `docs/branding/` (concepts and intermediate sizes), the superseded `docs/hacs-install-and-test.md` checklist (the README's Installation, Verification, and Firmware Compatibility sections replace it), and the gitleaks CI workflow.

## [0.3.0-beta.2] - 2026-07-09

### Added

- Acid reservoir tracking. The controller has no acid tank-level field, so remaining acid is estimated HA-side from its daily dosing (`0x0259` `DosingPumpSecs`) converted via the acid pump dose rate. New `number.*_acid_bottle_size`, `button.*_log_acid_refill`, and sensors `acid_remaining` (L), `acid_remaining_percent`, `acid_used_today` (mL), `acid_avg_daily`, `acid_days_remaining`, `acid_last_refill`. State is persisted across restarts and handles the controller's daily counter rollover. The seconds→mL conversion is provisional until validated against a real dose.
- Vendor "vomit" opening handshake (`0x006B` + `0x0005`) on every cloud connect, matching the vendor app's post-connect "logical connection notification". Combined with the escalating post-disconnect cooldown, a multi-day soak held mostly 15–30 minute sessions with automatic recovery from the relay's periodic kicks. Adds a diagnostic `logical_connection_established` flag.
- Corrected `0x0259` CellStatistics now exposes `cell_running_hours`, `low_salt_cell_running_hours`, and `filter_pump_minutes_today` sensors, plus `dosing_capable` and the acid pump dose rate from capabilities (`0x0069`).
- `halo-timer-card` UX rev (vendor-app parity): per-slot “Timer N” labels matching the AstralPool app, header refresh button (when the `button.*_refresh_timer_config` entity is available), “updated Xm ago” badge driven by the 0x0193 last-seen timestamp, and equipment chip filtering that hides valves/outlets/relays that the controller reports as not connected (selected-but-absent chips remain visible so a stale selection stays recoverable).
- `sensor.*_equipment_timer_summary` attributes now include `slot_labels` (vendor-app Timer N mapping), `equipment_catalog` (per-chip {key, label, present, kind} — includes valve custom names, GPO custom names, and PoolSpa-vs-Spa toggle), and `timer_config_last_seen` (ISO timestamp of the most recent 0x0193 readback). All driven from data already on `ChlorinatorLiveData`; no new wire reads required.

### Fixed

- `0x0259` CellStatistics parser was mislabelled against the vendor struct — it reported cell-reversal count as `operating_days` and dropped the acid/filter daily counters. Corrected to the real layout (cell_reversal_count, cell running hours, low-salt hours, previous-day load, acid dosing seconds today, filter pump minutes today). Fixes the affected diagnostic sensors and unlocks acid tracking. (Sensor keys `operating_days` / `today_cell_runtime_minutes` replaced by `cell_running_hours` / `low_salt_cell_running_hours` / `filter_pump_minutes_today`.)
- `0x0192` timer-state no longer corrupts the reported season. Validated against a live firmware-2.3 frame, it is the 4-byte current/next struct for equipment and lighting timers; the previous build derived the season from the active-slot byte, which mislabelled the season whenever a timer in slot 1/2 was active.
- A truncated or malformed cloud frame no longer kills the session. `_update_data` used to branch on the payload type even for parser-error frames, so a short `0x0514`/`0x0516` frame raised `KeyError` and tore down the receive loop (and the whole cloud session). Error frames are now recorded but not fed into the model.
- Manual pump-speed selector no longer flaps Medium↔High every 5-10s. The 0x0324 config carousel cycles sub-records every rotation; previously sub=0x00 (stale `manual_speed_action_code` echo — typically Medium from a connect-time default) and sub=0x03 (authoritative `configured_speed_code`) BOTH overwrote `pump_speed`, so the selector flipped on every rotation. sub=0x00 is now treated as diagnostic-only (still surfaced via `manual_speed_action_code` / `manual_speed_action`), and sub=0x03 is the sole authoritative source for the selector. An earlier fix gated sub=0x03; this pass closes the sub=0x00 side. Live-captured by Rob on the deployed beta.1 dashboard.
- Heat-demand write readback now tolerates the vendor controller's ack-then-update race. Live testing confirmed the first poll after a `0x0451` write returns the PRE-write snapshot even though the write lands; we now settle, re-poll once on mismatch, and only warn if the second poll also disagrees. End state was always correct — only the warning was spurious.
- Obsolete `number.halo_<SERIAL>_filter_period_minutes` / `..._sanitise_period_minutes` entities (replaced by the new fixed-duration selects) are now automatically purged from the entity registry on integration setup, so HACS users don't carry `unavailable` clutter forward.

### Added

- Heater demand schedule support via cmd `0x0451` (`HeaterDemandSettingsCharacteristic`).
  - New sensor: `sensor.halo_<SERIAL>_heat_demand_schedule` (compact summary: `Off` / `Always On` / `HH:MM-HH:MM`).
  - New binary sensors: `binary_sensor.halo_<SERIAL>_heat_demand_enabled`, `..._heat_demand_window_enabled`, `..._heat_demand_activated`.
  - New service: `astralpool_halo_cloud.write_heat_demand` with optional fields (enabled/window_enabled/start_hour/start_minute/stop_hour/stop_minute/activated). Omitted fields preserve the latest live snapshot.
  - `0x0451` is now in the mandatory startup-refresh tier alongside heater state.
- Bundled Lovelace card modules:
  - `custom:halo-timer-card` for staged equipment timer editing.
  - `custom:halo-schedule-view` for equipment schedule visualisation.
- The `equipment_timer_summary` sensor now includes `winter_slots` and `summer_slots` attributes so frontend cards can render both seasonal schedules from one entity.

### Changed

- Filter For Period and Sanitise For Period are now fixed-duration select entities using the same minute increments as Acid Dosing Hold. The old custom-minute number entities were removed because the controller exposes fixed maintenance program durations, not arbitrary timers.

## [0.3.0-beta.1] - 2026-05-20

First public beta on the road to 1.0. Substantial protocol-correctness work plus quality-of-life upgrades.

### Fixed

- **Light state parser was reading the wrong byte offsets in `0x012C`.** Zone colour bytes were being parsed as zone-on flags, causing phantom zones to appear "on" on single-zone hardware. The parser now matches the authoritative chlorinator-side struct (modes at `[0:4]`, colours at `[4:8]`, zone-on flags at `[8]`).
- **Error-info code labels were wrong for 4 of 11 mapped codes**, and 40+ valid codes were missing entirely. Reverse-engineered the full table from the vendor app's resource strings (`ST4ER{code}Text`). Notable corrections:
  - 707: was "SamplingOnly" -> actually "Dosing Disabled" (acid dosing turned off; severity Information)
  - 706: was "DownRate1" -> actually "Water Sampling" (AI-mode sampling notice)
  - 705: was "DownRate2" -> actually "Pump Protect"
  - 703: was "WaterTooCold" -> actually "Down Rating (rate 2)"
  - 708: was "DosingDisabled" -> actually "Water Too Cold"
- Removed the bogus `light_active_timer` sensor. The byte we were reading as a timer index was actually a zone colour. No such timer index exists in the chlorinator light-state struct.
- AI operating speed is now correctly gated on Auto mode (previously could surface stale values when the controller wasn't in Auto).
- Restored the `active_timer_slot` equipment sensor (regression introduced in 0.2.x).
- Zone manual mode now correctly reads from `0x012C` `zone1_mode` on cold start instead of staying "unknown" until the first state change.

### Added

- **Light capabilities readback (`0x012D`)**: new mandatory startup read. New sensors include `lighting_num_zones_in_use`, `lighting_model`, `onboard_light_enabled`, and per-zone multicolour flags.
- **Auto-hide unused zones.** Zone 2/3/4 entities now gate on `lighting_num_zones_in_use`, so single-zone systems no longer show three phantom zones.
- **Custom valve / equipment names.** Valves and outlets configured with custom names in the vendor app (e.g. "Blade", "Jets") now resolve to the user-configured strings via the cmd 27 vomit-sequence trigger + `0x051B` chunk reassembly. Falls back to the built-in enum label ("Other", "Pool Valve", etc.) when no custom name has been configured.
- **Built-in equipment-name readback (`0x0514` / `0x0516`).** Eight new diagnostic sensors expose resolved GPO and valve names with an `is_custom_name` attribute. Default-disabled.
- **`get_equipment_name(slot_index)` helper** resolves the controller's fixed equipment slot map (0-12: pool/spa, filter pump, heater, GPOs, valves, relays) to display names.
- **Firmware version sensor** sourced from `buildinfo.pbver`.
- **Four maintenance buttons**: Abort, Sanitise Until Tomorrow, Filter For Period, Sanitise For Period. (Skipped Sanitise+Clean — requires cleaner pump hardware not present in scope.)
- **Refresh Optional Values button** with 30-second rate limit. Re-reads optional-tier capabilities + equipment names on demand without triggering the full mandatory sweep.
- **Last-known value restore (`RestoreEntity`)** for 25+ sensors that benefit from persistence across HA restarts (chemistry, temps, most setpoints, capabilities, firmware, counters, timer config, acid-hold). Live-only sensors that should never restore (pH/ORP watermarks, heater setpoint, timer pump speed) are deliberately excluded.
- Error-info sensor now exposes attributes: `severity` (Information / Warning / Fault), `category` (Hardware / Sensor / Pump / Heater / Chemistry / Lighting / Solar / Cell / Flow / Acid / Maintenance / Firmware / Network), `reason`, `recommended_action`, `raw_code`.
- New `controller_notice_active` binary sensor (default-disabled): True when any controller notice is present, regardless of severity.
- New `controller_fault_active` binary sensor (default-disabled, device_class=problem): True only when a hardware/equipment fault is present (severity Fault). Excludes informational notices like "Dosing Disabled".
- Full error-code reference table now covers 50+ codes across Hardware, Sensor, Pump, Heater, Chemistry, Lighting, Solar, Cell, Flow, Acid, and Firmware categories.
- Receive watchdog: detects dead cloud connections when the server stops sending messages (11-second timeout). Previously the integration could sit in a zombie connection for 30+ seconds before recovery.
- `dataexchangeerror` from the cloud relay is now treated as a fatal session event, triggering immediate clean disconnect and reconnect rather than silent continuation.
- Server-initiated `disconnect` messages are handled as clean session-end signals.
- Equipment timer write support via service `astralpool_halo_cloud.write_equipment_timer`. Configure any of 8 equipment timer slots per season (Winter/Summer): start/stop time, enabled flag, equipment mask (13 fields covering pool/spa, filter pump, heater, outlets, valves, relays), pump speed, and start/stop mode (Normal/Dusk/Dawn). The controller persists immediately and the integration reads back the slot to confirm. EXPERIMENTAL — protocol fully decoded from vendor app, but live writes have not been validated on hardware; use carefully and verify behaviour with the vendor app.
- `select.halo_<SERIAL>_timer_season` lets HA toggle between Winter and Summer (independent slot sets per season).
- Full timer slot readback: 8 equipment slots per season are now read into ChlorinatorLiveData (current season at startup, either season on demand) and exposed via `equipment_timer_summary` sensor attributes. New `refresh_timer_config` button forces a re-read (30s rate-limited).
- Light timer writes and heat-demand window writes are NOT implemented in this beta. Light timers wait on a season-behaviour clarification; heat-demand window is a separate workstream.

### Changed

- `light_zone_mode` sensors renamed to `light_zone_manual_mode` for clarity. The new name reflects that the value is the user-set manual mode (Off / Auto / On), not the live output state.
- README rewritten as a HACS-facing document. Disclaimer added: unofficial, reverse-engineered, not affiliated with AstralPool / Astral / Fluidra / Astral Labs.
- Default state for Blade / Jets enum-based equipment is now "Off" rather than carrying stale values across reconnects.

### Removed

- `water_too_cold` HA binary sensor. Temperature "too cold" is user-relative; this didn't belong as a built-in.
- `light_active_timer` sensor (see Fixed above — was always parsing a colour byte).

### Internal

- New parsers: `_parse_light_state` (corrected layout), `_parse_light_capabilities`, `_parse_valve_custom_name_chunk`, equipment setup parsers for `0x0514` / `0x0516`.
- New WebSocket method: `request_custom_names_vomit()` triggers cmd 27 vomit-sequence emission.
- `ChlorinatorLiveData` gained `valve_custom_names: dict[int, str]`, lighting capability fields, equipment name fields, and firmware metadata.
- Test count: ~110 → 181 across the beta cycle.

## [0.2.4] - prior release

Previous public release. See git history for details.

[Unreleased]: https://github.com/robmarkoski/pychlorinator-cloud/compare/v0.3.0-beta.1...HEAD
[0.3.0-beta.1]: https://github.com/robmarkoski/pychlorinator-cloud/compare/v0.2.4...v0.3.0-beta.1
