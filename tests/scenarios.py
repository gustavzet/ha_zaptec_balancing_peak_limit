"""Scenario tests for the blueprint.

Run:  pip install pyyaml jinja2
      python tests/scenarios.py [path/to/blueprint.yaml]

Exits with code 1 if any hard problem is found (hour over target, main fuse
exceeded, limit above the charger fuse, start/stop flip within 60 s, start in
the last 10 minutes, dropped trigger). "STEP UP LOWERED SOON" is reported as a
warning: it is expected when a load appears right after a step up, or for a
3-phase car whose phase count is only known once it draws power.
"""
import os, sys, random, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from harness import Sim

PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    HERE, '..', 'blueprints', 'automation', 'zaptec_balancing_peak_limit.yaml')

def standby(t):
    base = 0.22 + (0.1 if (t.minute + t.hour * 60) % 40 < 15 else 0) + random.uniform(-0.02, 0.04)
    return base

def profile(extra_fn=lambda t: (0, None)):
    def f(t):
        kw, split = extra_fn(t)
        sb = standby(t)
        total = sb + kw
        if split is None:
            return total, (1/3, 1/3, 1/3)
        # extra load on given phases
        s = [sb / 3 + kw * split[i] for i in range(3)]
        return total, tuple(x / total for x in s)
    return f

def between(t, a, b):
    m = t.hour * 60 + t.minute
    return a <= m < b

S = []
def scenario(fn):
    S.append(fn); return fn

@scenario
def quiet_night():
    s = Sim(PATH); s.house_fn = profile(); s.run(240); return 'Quiet night, start 22:00', s

@scenario
def start_mid_hour():
    s = Sim(PATH, start=dt.datetime(2026, 11, 26, 22, 31, 10)); s.house_fn = profile(); s.run(120)
    return 'Charging starts 22:31', s

@scenario
def start_late():
    s = Sim(PATH, start=dt.datetime(2026, 11, 26, 22, 52, 0)); s.house_fn = profile(); s.run(70)
    return 'Charging starts 22:52 (last 10 min)', s

@scenario
def evening_load():
    s = Sim(PATH); s.house_fn = profile(lambda t: (0.35, None)); s.run(180); return 'Evening, house +0.35 kW all the time', s

@scenario
def dishwasher():
    dw = lambda t: (2.0, (1, 0, 0)) if (between(t, 22*60+56, 23*60+12) or between(t, 23*60+35, 23*60+45)) else (0.05, None)
    s = Sim(PATH); s.house_fn = profile(dw); s.run(150); return 'Dishwasher 22:56-23:12 and 23:35-23:45', s

@scenario
def kettles():
    k = lambda t: (2.0, (0, 1, 0)) if any(between(t, a, a + 3) for a in (22*60+10, 22*60+48, 23*60+22, 23*60+57)) else (0, None)
    s = Sim(PATH); s.house_fn = profile(k); s.run(150); return 'Kettle 3 min at 22:10, 22:48, 23:22, 23:57', s

@scenario
def oven_same_phase_guest_mode():
    oven = lambda t: (4.5, (1, 0, 0)) if between(t, 22*60+20, 23*60+0) else (0, None)
    s = Sim(PATH, target=20); s.house_fn = profile(oven); s.run(90)
    return 'Target 20 (guest mode), oven 4.5 kW on the car phase', s

@scenario
def guest_3phase():
    s = Sim(PATH, target=8, car_phases=3, car_max=16); s.house_fn = profile(); s.run(120)
    return 'Guest 3-phase car, target 8 kW', s

@scenario
def guest_3phase_full():
    s = Sim(PATH, target=20, car_phases=3, car_max=16, charger_fuse=25, charger_buffer=1)
    s.house_fn = profile(); s.run(60)
    return 'Guest 3-phase car, target 20, charger fuse 25', s

@scenario
def smart_off_on():
    ev = {30: lambda s: setattr(s, 'smart_on', False), 75: lambda s: setattr(s, 'smart_on', True)}
    s = Sim(PATH); s.house_fn = profile(); s.run(150, ev)
    return 'EV Smart Charging off 22:30-23:15', s

@scenario
def car_full():
    ev = {100: lambda s: setattr(s, 'car_full', True)}
    s = Sim(PATH); s.house_fn = profile(); s.run(130, ev); return 'Car full at 23:40', s

@scenario
def sensor_glitch():
    ev = {20: lambda s: setattr(s, 'unavailable_until', s.t + dt.timedelta(minutes=2)),
          85: lambda s: setattr(s, 'unavailable_until', s.t + dt.timedelta(minutes=2))}
    s = Sim(PATH); s.house_fn = profile(); s.run(120, ev); return 'Total power unavailable 2 min at 22:20 and 23:25', s

@scenario
def target_change():
    ev = {15: lambda s: setattr(s, 'target', 3.0), 70: lambda s: setattr(s, 'target', 1.84)}
    s = Sim(PATH); s.house_fn = profile(); s.run(120, ev); return 'Target 1.84 -> 3.0 at 22:15 -> 1.84 at 23:10', s

@scenario
def slow_car_start():
    s = Sim(PATH, start_delay=120); s.house_fn = profile(); s.run(120); return 'Car takes 2 min to start', s

@scenario
def unplug_replug():
    ev = {40: lambda s: setattr(s, 'connected', False), 50: lambda s: setattr(s, 'connected', True)}
    s = Sim(PATH); s.house_fn = profile(); s.run(90, ev); return 'Unplugged 22:40-22:50', s

@scenario
def stale_meter_over():
    # previous hour ends slightly over target while charging -> stale meter at :00
    bump = lambda t: (0.6, None) if between(t, 22*60+57, 23*60) else (0, None)
    s = Sim(PATH, meter_reset_lag=8); s.house_fn = profile(bump); s.run(90)
    return 'Hour ends over target, meter resets 8 s late', s

@scenario
def guest_3phase_low_target():
    s = Sim(PATH, target=5, car_phases=3, car_max=16); s.house_fn = profile(); s.run(90)
    return 'Guest 3-phase car, target 5 kW', s

@scenario
def custom_settings():
    # Advanced inputs: 5 min delay ignores a 4 min kettle; logbook off
    k = lambda t: (2.0, (0, 1, 0)) if between(t, 22*60+20, 22*60+24) else (0, None)
    s = Sim(PATH); s.house_fn = profile(k)
    s.trig_for_override = 300
    s.overrides = {'_logbook': False}
    s.run(60)
    return 'Custom settings: 5 min delay, 4 min kettle at 22:20', s

@scenario
def plug_in_late():
    # fresh start at 22:52 must start at once (not wait for 23:00)
    ev = {0: lambda s: setattr(s, 'connected', False), 52: lambda s: setattr(s, 'connected', True)}
    s = Sim(PATH); s.house_fn = profile(); s.run(75, ev)
    first = [t for t, o, n, *_ in s.log if o == 0 and n >= 6]
    if not first or first[0].strftime('%H:%M') > '22:53':
        s.events.append((s.t, 'FRESH START AT :52 DID NOT START AT ONCE'))
    return 'Plugged in at 22:52 (fresh start in last 10 min)', s

@scenario
def replug_after_pause():
    # evening load makes it pause late in the hour; unplug + replug at 22:52 is a fresh start
    ev = {48: lambda s: setattr(s, 'connected', False), 52: lambda s: setattr(s, 'connected', True)}
    s = Sim(PATH, target=1.75); s.house_fn = profile(lambda t: (0.3, None)); s.run(75, ev)
    return 'Evening, unplug 22:48, plug in 22:52', s

@scenario
def stale_charge_power():
    # Situation from a real log: the charger reports 1.39 kW while the meter total is
    # still 0.27 kW (meter not updated yet). No step-up may be planned on these values.
    s = Sim(PATH, start=dt.datetime(2026, 11, 26, 23, 15, 20))
    s.house_fn = lambda t: (0.27, (1/3, 1/3, 1/3))
    s.limit = 6; s.car_a = 0.0; s.car_on_since = s.t
    s.updated_on = s.t - dt.timedelta(hours=1, minutes=15)   # start signal set at 23:00 (UTC)
    s.used = 0.07
    s.step_world(0)
    s.reported_charge_w = 1390; s.next_charge_report = s.t + dt.timedelta(minutes=5)
    s.car_state = lambda: 'connected_charging'
    ctx = s.run_automation('tick')
    new = int(str(ctx['new_limit']).split()[0])
    if new > 6 and ctx['house_kw'] < 0.2:
        s.events.append((s.t, f"STEP-UP PLANNED ON INCONSISTENT READINGS: 6 -> {new} A, house {ctx['house_kw']} kW"))
    s.hour_totals = []
    return 'Stale charger power reading (1.39 kW reported, meter total 0.27 kW)', s

@scenario
def charger_ahead_of_meter():
    # Like a real log: charger reports within 3 s, HAN meter only every 10 s
    s = Sim(PATH, meter_interval=10, charge_report='fast', charge_delay=3)
    s.house_fn = profile(lambda t: (0.05, None)); s.run(120)
    return 'Charger reading ahead of the meter (meter every 10 s)', s

@scenario
def meter_ahead_of_charger():
    # The reverse: meter instant, charger reading 30 s late
    s = Sim(PATH, meter_interval=0, charge_report='fast', charge_delay=30)
    s.house_fn = profile(lambda t: (0.05, None)); s.run(120)
    return 'Meter ahead of the charger reading (charger 30 s late)', s

@scenario
def evening_meter_ahead():
    # Evening load + charger reading 30 s late: must not pause because the car looks like house load
    s = Sim(PATH, target=1.75, meter_interval=10, charge_report='fast', charge_delay=30)
    s.house_fn = profile(lambda t: (0.3, None)); s.run(120)
    return 'Evening, target 1.75, charger reading 30 s late', s

def _smart_start(meter_interval, charge_delay, house=0.27):
    ev = {0: lambda s: setattr(s, 'smart_on', False), 15: lambda s: setattr(s, 'smart_on', True)}
    s = Sim(PATH, target=1.75, start_delay=17, meter_interval=meter_interval,
            charge_report='fast', charge_delay=charge_delay)
    s.house_fn = lambda t: (house, (1/3, 1/3, 1/3))
    s.run(60, ev)
    # the first step-up after the car starts must fit the real house load
    ups = [(t, o, n, ctx) for t, o, n, tr, ctx in s.log if o >= 6 and n > o]
    if ups:
        t, o, n, ctx = ups[0]
        h_rem = (3600 - (t.minute * 60 + t.second)) / 3600
        need = (house + n * 0.235) * h_rem + s.used_at(t) - 1.75 if hasattr(s, 'used_at') else 0
        if ctx['house_kw'] < house - 0.1:
            s.events.append((t, f"STEP-UP {o}->{n} A PLANNED WITH HOUSE {ctx['house_kw']} kW (real {house})"))
    return s

@scenario
def smart_start_charger_ahead():
    s = _smart_start(meter_interval=10, charge_delay=3)
    return 'Smart charging starts 22:15, charger reading ahead of meter', s

@scenario
def smart_start_meter_ahead():
    s = _smart_start(meter_interval=0, charge_delay=30)
    return 'Smart charging starts 22:15, meter ahead of charger reading', s

@scenario
def short_spike_early():
    # Real log: a 1.5 kW spike for about 15 s early in the hour paused charging (projected as lasting all hour)
    spike = lambda t: (1.25, None) if (t.hour, t.minute) == (22, 10) and t.second < 15 else (0, None)
    s = Sim(PATH, target=1.75); s.house_fn = profile(spike); s.run(60)
    if any(o >= 6 and n == 0 for t, o, n, *_ in s.log):
        s.events.append((s.t, 'PAUSED BY A 15-SECOND SPIKE'))
    return 'Short 1.5 kW spike (15 s) at 22:10', s

if __name__ == '__main__':
    hard = warn = 0
    for fn in S:
        name, sim = fn()
        # in these scenarios the house alone (or a target change) makes the target unreachable
        unreachable = name.startswith(('Dishwasher', 'Target 1.84', 'Hour ends over'))
        txt, probs = sim.report(name, target_ok=not unreachable)
        for p in probs:
            if p.startswith('STEP UP LOWERED SOON'):
                warn += 1
            else:
                hard += 1
        print(txt); print()
    print(f'HARD PROBLEMS: {hard}   WARNINGS: {warn}')
    sys.exit(1 if hard else 0)
