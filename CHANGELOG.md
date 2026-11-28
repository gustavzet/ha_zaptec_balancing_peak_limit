# Changelog

## 1.0.0 (2026-11-28)

First release. Based on svenakela's Zaptec EV Charger Balancing (2024-01-05).

### Added
- Hourly peak limiting against a target from a Number helper, using an hourly Utility Meter.
- One steady current per hour; step-ups only to levels that can be held until :00, never in the last 10 minutes.
- 3-minute rule for sustained over-target load (template trigger), and immediate reaction in the last 9 minutes.
- Pause only when even 6 A doesn't fit (with 0.03 kWh tolerance); restart after at least 5 minutes.
- Start signal is held while the car wakes up, instead of being switched off again.
- Automatic 1-phase/3-phase detection.
- Logbook entry with the reason for every change.
- Scenario test suite and GitHub Actions workflow.

### Fixed (compared to the original blueprint)
- Phase currents were compared as text, so "9.1" counted as higher than "16.2". They are now compared as numbers.
- Unknown charger states leave the current unchanged, as in the original.

### Changed
- `mode: queued` instead of `single`, so a trigger is never dropped while another run is in progress.
