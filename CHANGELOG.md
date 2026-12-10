# Changelog

## 1.3.4 (2026-12-10)

### Fixed
- **A short spike could pause charging.** "Pause at the last possible moment" assumed that the house load at that instant would last for the rest of the hour. A 1.5 kW spike lasting about 15 s early in the hour then looked like it needed a 47-minute pause starting at once, so charging paused for 5 minutes for nothing. The pause decision is now a template trigger (`pause_deadline`) that must have been true for the sustained over-target delay (default 3 min). The deadline is moved earlier by the same delay, so a pause for a lasting load still fits.

### Added
- Test scenario for a 15-second spike early in the hour. The test harness now emulates all template triggers of the blueprint.

## 1.3.3 (2026-12-09)

### Changed
- **Waits for consistent readings instead of guessing.** The HAN meter updates about every 10 s and the charger at its own pace, so right after a change one can be ahead of the other. In a real log the car had started (charger 1.39 kW) while the meter still showed 0.27 kW, which led to a step-up from 6 to 9 A instead of 8 A. Planning, step-ups, lowering a held start signal and pausing for the peak now wait until:
  - the charger reading is not higher than the meter's total (charger ahead of the meter), and
  - at least 60 s have passed since the last current change and the last charger state change (meter ahead of the charger reading, which can't be seen in the values).
  Fuse protection, "budget used up", lowering at the start of an hour and the 3-minute rule still act at once. A new start only waits if the readings clearly disagree.
- This replaces the fixed 0.2 kW minimum house load from 1.3.2, so nothing depends on a particular house's standby load.

### Added
- The test harness can model sensor timing: HAN meter sampled every 10 s, charger power reported a few seconds early or 30 s late.
- Test scenarios for EV Smart Charging starting the car mid-hour with the charger reading ahead of, or behind, the meter.

## 1.3.2 (2026-12-09)

### Fixed
- **Stale charger power readings no longer hide the house load.** The reported charger power can be stale, e.g. still showing 1.4 kW while the car has not started drawing yet. The house load then became 0 kW in the calculation, and a step-up could be one step too high. The car's share is now capped at the meter's total minus a minimum house load of 0.2 kW (standby).

### Added
- Test scenario with a stale charger power reading at a start.

## 1.3.1 (2026-12-06)

### Added
- **Version number in the blueprint description**, with a link to this changelog, so you can see in Home Assistant which version is installed (Settings → Automations & scenes → Blueprints, or when editing an automation that uses it).
- **Version check in the tests:** the version in the blueprint description must match the newest entry in this changelog.

## 1.3.0 (2026-12-06)

### Changed
- **A fresh start can start in the last 10 minutes of the hour.** Previously, plugging in at e.g. 11:50 waited until 12:00. Now only a restart after this automation's own pause waits for the next hour. A start counts as fresh when the automation hasn't changed the charger this hour, or when the charger's own state changed more than 2 minutes after the last current change (plugged in, new session). The 5 minutes between changes still applies.

### Added
- Test scenarios for plugging in late in the hour, and for unplugging and plugging in again after a peak pause.

## 1.2.0 (2026-12-02)

### Changed
- **Pausing at the last possible moment.** When even 6 A doesn't fit for the rest of the hour, it no longer pauses after 3 minutes. It keeps charging and pauses at the last moment that still allows the needed pause plus a restart before the no-start window. The pause is just as long, but a temporary load (e.g. 20 minutes of cooking at 0.4 kW) often stops in time, so no pause is needed at all. Lowering steps above 6 A still uses the 3-minute delay.
- **"Budget used up" allows the tolerance.** Charging no longer stops at :59 when the hour has used exactly the target.

### Fixed
- Right after a start, the lagging charger power could make the car count as house load. The car is now assumed to draw the set current until the reading settles.

## 1.1.0 (2026-11-28)

### Added
- **Advanced settings** in a collapsible section of the blueprint. All defaults match 1.0.0, so behaviour is unchanged unless you change them:
  - **Write changes to the logbook** (on/off)
  - **Planning margin** (0.1 kW per phase)
  - **Sustained over-target delay** (3 min)
  - **Tolerance** (0.03 kWh)
  - **Immediate-reaction window** (last 9 min)
  - **No start or step-up window** (last 10 min)
  - **Grid voltage** (230 V)
- A test scenario for non-default settings: a 5-minute delay with a 4-minute kettle gives one step down instead of a pause.

### Changed
- Requires Home Assistant 2024.6 or newer, for collapsible input sections.
- The test harness caches compiled templates. A full test run takes seconds instead of about 6 minutes.
- The test harness reads input defaults from the blueprint, including collapsible sections.

## 1.0.0 (2026-11-28)

First release. Based on svenakela's [Zaptec EV Charger Balancing](https://github.com/svenakela/ha/tree/main/zaptec) (2024-01-05). The fuse balancing logic is kept, and hourly peak limiting is added on top.

### Added
- **Hourly peak limiting.** Keeps the hourly average power under a target taken from a Number helper, using an hourly Utility Meter on total imported energy.
- **One steady current per hour.** At the start of each hour, or when charging starts, it picks the highest current that uses the rest of the hour's budget, and holds it.
- **Step-ups that last.** When unused budget builds up, it steps up to the highest level that can be held until :00, which can be more than 1 A. It never steps up with less than 10 minutes left, so there are no short bursts.
- **3-minute rule.** A template trigger (`sustained_over`) lowers the current, or pauses, when the hour has been heading over the target for 3 minutes. Short spikes such as a kettle are ignored.
- **Immediate reaction in the last 9 minutes**, when there is no time left to compensate.
- **Lowers to the best fit** (without the planning margin) instead of pausing. It pauses only when even 6 A doesn't fit. If 6 A would end at most 0.03 kWh over the target, it keeps charging at 6 A.
- **Steady restarts.** No new start in the last 10 minutes of an hour. After a pause it waits at least 5 minutes and needs room for 6 A.
- **Start signal is held** while the car is waiting (`connected_requesting`), and only lowered if it no longer fits. This avoids start/stop flips while the car wakes up, and while EV Smart Charging has not yet authorized charging.
- **Planning margin** of 0.1 kW per phase, so normal standby variation (fridge, freezer, heat pump fan) doesn't cause mid-hour drops.
- **Automatic 1-phase/3-phase detection** from charger power and current limit. Above 4.2 kW always counts as 3 phases. The ratio is only used once the power reading is stable, 5 minutes after a change. A 3-phase car that draws more than planned after starting is corrected at once.
- **Lagging charger power handled.** Right after a change, the car is assumed to draw at least the set current, since the reported charge power lags.
- **Automatic W/kW detection** for the power sensors.
- **Logbook entry for every change**, with the trigger, charger state, energy used, total/car/house power, phases, planned and fitting current, fuse limit, target and minutes into the hour.
- **Scenario test suite** (`tests/`) with 17 simulated scenarios, run by a GitHub Actions workflow on every push.

### Fixed
Bugs in the original blueprint:
- **Phase currents were compared as text**, so for example "9.1" counted as higher than "16.2", and fuse protection often looked at the wrong phase. They are now compared as numbers.
- **Current sensor inputs filtered on `device_class: energy`.** They now filter on `current`.

Bugs found and fixed during development:
- **Overshoot in the evening (about 1.9 kWh at a 1.84 kWh target).** A rule allowed 6 A to continue while the hour was up to 0.2 kWh "ahead of pace". It is replaced by the 3-minute rule.
- **Late reaction to a big load at the end of the hour** (dishwasher at :56). It is now handled by the immediate reaction in the last 9 minutes.
- **Start signal switched off 20 seconds after a start** because the car had not begun drawing yet. This repeated every 5 minutes with ever higher currents.
- **Never started** when the power cap allowed only 6 A while starting required room for 7 A.
- **Unnecessary pause after a small load** instead of lowering one step, and short bursts at high current after a pause near the end of the hour.
- **Dropped triggers.** With `mode: single`, the 3-minute trigger was ignored if it fired during a regular run. Now `mode: queued`.
- **Stale meter value at :00.** The hourly Utility Meter resets a few seconds after the hour, which could cause a wrong pause and a 5-minute wait. Its value is now ignored for the first 30 seconds of each hour.
- **3-minute timer carried over from the previous hour.** The trigger is now false during the first minute of each hour.
- **Wrong phase detection** after lowering the current (lagging power reading), and when the current limit is above what the car takes.
- **Drop to 6 A or pause at :58–:59** caused by end-of-hour rounding in the projection.
- **Mid-hour drops shortly after a step-up**, caused by standby variation and lagging charger power.
- **Switching between 6 and 7 A** at the edge of the target, and for 3-phase cars, where 1 A is about 0.7 kW.

### Changed
- **Unknown charger states** leave the current unchanged, as in the original, instead of setting it to 0.
- **No charging-phases input.** Phases are detected automatically.

### Development history
How the logic evolved before this release:
1. A separate package (utility meter, template sensor, automation) that set the charger current every minute from an hourly budget, next to the original blueprint.
2. Smoothing and hysteresis: lower at once, raise after 5 minutes, pause and resume with delays.
3. Merged into a single blueprint together with the original fuse balancing.
4. Automatic phase detection replaced the "Charging phases" input.
5. Raising required room for 2 A to stop 6/7 A switching.
6. "Steady mode": the target also became a momentary power cap, with no catch-up at the end of the hour.
7. Planning once per hour and holding, lowering only for surprise loads or the fuse.
8. Step-ups to levels that can be held until :00, first 1 A at a time, then the highest sustainable level.
9. Margin and dead band against standby variation, and handling of lagging charger power.
10. The 3-minute sustained over-target trigger, then the immediate reaction in the last 9 minutes.
11. A scenario test harness, then a round of fixes based on its findings (queued mode, stale meter, phase detection, tolerance before pausing).
12. Logbook explanations for every change.
