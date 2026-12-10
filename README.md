# Zaptec EV Charger Balancing + Peak Limiting

[![Tests](https://github.com/gustavzet/ha_zaptec_balancing_peak_limit/actions/workflows/tests.yml/badge.svg)](https://github.com/gustavzet/ha_zaptec_balancing_peak_limit/actions/workflows/tests.yml)

A Home Assistant blueprint for Zaptec chargers that keeps your **hourly average power** under a target while charging as fast as that allows, with steady currents instead of constant up and down.

It is made for grid tariffs that charge for your highest hourly peaks (effektavgift), such as Tekniska verken's average of the five highest hours per month. It also protects your main fuse and charger fuse, using the load balancing from [svenakela's Zaptec EV Charger Balancing](https://github.com/svenakela/ha/tree/main/zaptec).

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fgustavzet%2Fha_zaptec_balancing_peak_limit%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fzaptec_balancing_peak_limit.yaml)

## What it does

- **Plans one steady current per hour.** At the start of each hour, or when charging starts, it picks the highest current that uses the rest of the hour's budget, and holds it.
- **Uses the whole budget without bursts.** When unused budget builds up, it steps up to a level that can be held until :00. It never steps up in the last 10 minutes, so there are no short peaks.
- **Ignores short spikes, reacts to real load.** A kettle for a few minutes changes nothing. If the hour has been heading over the target for 3 minutes, or at once in the last 9 minutes of the hour, the current is lowered to what fits.
- **Pauses as late as possible.** If even 6 A doesn't fit, it keeps charging and pauses at the last moment that still allows a restart before the end of the hour. A pause is just as long either way, and a temporary load (cooking, a dishwasher cycle) often stops before then, so no pause is needed.
- **Doesn't stop and start.** It never stops and restarts within minutes. A start signal is held while the car wakes up. After a pause it waits at least 5 minutes before starting again, and it doesn't restart in the last 10 minutes of the hour. A fresh start, when you plug in the car or a new charging session begins, can start at any time.
- **Protects the fuses.** Main fuse and charger fuse balancing works as in the original and always has priority.
- **Detects 1-phase and 3-phase cars** automatically.
- **Explains itself.** Every change is written to the logbook with the reason and the key values.

Example night with a 1.84 kW target and about 0.25 kW standby load (1-phase car):

```
22:00  6 A   steady level for the full hour
22:20  7 A   enough unused budget to hold 7 A until 23:00
23:00  6 A   new hour
23:18  7 A
```
Every hour ends just under the target: 1.83–1.84 kWh. This is from the simulator in `tests/`.

## Requirements

- Home Assistant 2024.6 or newer, with the [Zaptec integration](https://github.com/custom-components/zaptec) 0.8.2 or newer
- A HAN meter, for example a Slimmelezer, that provides:
  - current per phase (L1, L2, L3)
  - total import power (W or kW)
  - total imported energy (kWh)

## Which version do I have?

The blueprint description in Home Assistant starts with **Version x.y.z**. Compare it with the newest entry in [CHANGELOG.md](CHANGELOG.md). To update, open Settings → Automations & scenes → Blueprints, then ⋮ → **Re-import blueprint** on this blueprint, and reload automations.

## Installation

1. Import the blueprint with the button above, or copy `blueprints/automation/zaptec_balancing_peak_limit.yaml` to `config/blueprints/automation/` and reload automations.
2. Create two helpers (Settings → Devices & services → Helpers):
   - **Utility Meter**: input sensor = your total imported energy (e.g. `sensor.cumulative_active_import`), meter reset cycle = **Hourly**.
   - **Number**: name "Peak target", min 2, max 20, step 0.1, unit kW, display mode input field. Then set it to your target (see below).
3. Create an automation from the blueprint and fill in:

| Input | Example |
|---|---|
| Current L1 / L2 / L3 | `sensor.current_phase_1` … `_3` |
| Main Fuse Limit | Your main fuse, e.g. 25 A |
| Current Limit Main Safe Buffer | 2 A |
| Charger Fuse Limit | **The charger's own breaker**, e.g. 16 A |
| Current Limit Charger Safe Buffer | 1 A |
| Total import power | `sensor.momentary_active_import` |
| Charger power | The Zaptec charger's charge power sensor |
| Energy this hour | The hourly Utility Meter helper |
| Peak target | The Number helper |

The **Advanced** section (collapsed) can be left as is. See [Advanced settings](#advanced-settings).

4. If you used svenakela's original balancing blueprint, disable that automation. Two automations must not set the same charger current.

## Choosing the peak target

The fee is based on your highest hours, so charging below the level your house already reaches on its worst days costs nothing extra.

- **Best value:** your current 5th-highest hourly peak this month, or however many peaks your grid company counts.
- **Lowest sensible value:** standby load + about 1.6 kW for a 1-phase car, since 6 A is about 1.4 kW. Below that the car can't charge steadily.
- **Guest mode:** set the target to 20 kW to switch peak limiting off. Fuse protection still applies.

If you use [EV Smart Charging](https://github.com/jonasbkarlsson/ev_smart_charging), set its charging speed (%/h) to what the car actually gets at your target, so it books enough hours.

## Advanced settings

All have defaults that match the recommended behaviour.

| Setting | Default | When to change it |
|---|---|---|
| Write changes to the logbook | on | Turn off once everything works, to keep the logbook clean |
| Planning margin | 0.1 kW per phase | Higher if your standby load varies a lot (fewer mid-hour drops, slightly slower charging) |
| Sustained over-target delay | 3 min | Longer to ignore longer loads above 6 A, e.g. 5 min for a 4-minute kettle (pausing always waits until the last possible moment) |
| Tolerance | 0.03 kWh | How far over the target an hour may end before it reacts or pauses |
| Immediate-reaction window | 9 min | The last minutes of the hour with no delay before reacting |
| No start or step-up window | 10 min | The last minutes of the hour with no restart after a peak pause and no step-up (a fresh start is always allowed) |
| Grid voltage | 230 V | Used to convert amps to kW |

Two values are fixed on purpose: **6 A minimum**, from the charging standard, and **at least 5 minutes between increases**, as in the original blueprint, to spare the Zaptec cloud API.

## How it decides

Every 20 seconds:

```
expected at :00 = energy used this hour + power right now × time left
```

| Situation | Action |
|---|---|
| New hour, or charging starts | Highest steady current for the rest of the hour (with a 0.1 kW margin per phase) |
| Unused budget, at least 10 min left, 5 min since last change | Step up to the highest level that can be held until :00 |
| Heading over the target for 3 minutes (the delay), above 6 A | Lower to what fits |
| Not even 6 A fits for the rest of the hour | Keep 6 A until the last moment that still allows the needed pause plus a restart before the no-start window, then pause. The reason must have lasted as long as the delay (3 min), so a short spike does not cause a pause |
| Last 9 minutes (the window) and heading over | Lower or pause immediately (unless 6 A ends within the tolerance) |
| Car waiting to start | Hold the start signal; only lower it if it no longer fits |
| Fresh start (plugged in, new session) | Start at once with the highest current that fits until :00, also in the last 10 minutes |
| Restart after a peak pause | At least 5 min after the pause and not in the last 10 minutes |
| Main or charger fuse | Lower or stop immediately, as in the original |

The hourly meter's old value is ignored for the first 30 seconds of each hour, since it resets a moment after :00.

**Readings that don't agree yet.** The HAN meter updates about every 10 seconds, and the charger reports at its own pace. So right after a start, stop or current change, one of them can show the new situation before the other. Planning, step-ups, starting from a held start signal and pausing for the peak therefore wait until the readings are consistent, i.e. the car doesn't draw more than the meter's total, and at least 60 seconds have passed since the last current change and the last charger state change. Fuse protection, "budget used up", lowering at the start of an hour and the 3-minute rule are not delayed.

## Logbook

Each change looks like this:

```
6 -> 0 A (tick, connected_charging) | used 0.01 kWh, total 1.71 kW, car 1.41 kW,
house 0.3 kW, ph 1, plan 5 A, fit 6 A, fuse 15 A, target 1.84 kW, 0 min into hour
```

- `tick` is the regular run. `sustained_over` means the 3-minute rule.
- `plan` is the current that fits with margin, `fit` without margin.
- `fuse` is the limit from fuse balancing.

## Limitations

- **A 3-phase car starts as if it were 1-phase.** The phase count is only known once it draws power, so it is corrected after about 2 minutes.
- **Some hours can't stay under the target.** If the house alone uses more than the target, for example a dishwasher at the end of an hour, pausing the car can't keep the hour under it.
- **Tolerance:** an hour can end up to about 0.03 kWh over the target (the Tolerance setting).
- **Changes are spaced out.** Zaptec changes are at least 5 minutes apart when raising, as in the original blueprint.

## Tests

`tests/` contains a simulator that renders the blueprint's templates with Home Assistant-like type handling, and runs 20 scenarios: quiet night, evening load, dishwasher, kettles, guest mode with an oven on the car's phase, 3-phase guest cars, EV Smart Charging on/off, car full, unplugging, sensor dropouts, target changes, slow car start, a late meter reset, non-default advanced settings, and plugging in late in the hour. A full run takes a few seconds.

```bash
pip install pyyaml jinja2
python tests/scenarios.py
```

The tests run automatically on every push (GitHub Actions). They are a simulation, not a real Home Assistant instance.

## Credits and license

Fuse balancing logic by [svenakela](https://github.com/svenakela/ha) (MIT). Peak limiting and the changes listed in [CHANGELOG.md](CHANGELOG.md) by gustavzet. Released under the [MIT License](LICENSE).
