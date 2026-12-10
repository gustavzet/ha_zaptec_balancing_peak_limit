"""Test harness for blueprints/automation/zaptec_balancing_peak_limit.yaml.

Renders every action template of the blueprint (incl. the original fuse
balancing) with HA-like native type parsing, and simulates:
  - house load per phase, car on L1 (1-phase) or 3-phase guest car
  - car start delay after the limit goes >= 6 A, car max current
  - Zaptec cloud: updated_on bumped on each limit change, charge power
    reported filtered and late
  - utility meter (hourly) resetting a couple of seconds after :00
  - EV Smart Charging switching charging on/off, car becoming full
  - automation mode single/queued with the sustained_over template trigger
"""
import ast, datetime as dt, random, yaml
from jinja2 import Environment, Undefined

class _L(yaml.SafeLoader):
    pass
_L.add_constructor('!input', lambda l, n: '__in__' + l.construct_scalar(n))

def ha_parse(s):
    s = s.strip()
    try:
        v = ast.literal_eval(s)
        if isinstance(v, (int, float, bool)):
            return v
    except Exception:
        pass
    return s

def jfloat(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default

def jint(v, default=0):
    try:
        return int(float(v))
    except Exception:
        return default

class Sim:
    def __init__(self, path, *, target=1.84, main_fuse=25, safe_buffer=2,
                 charger_fuse=16, charger_buffer=1, car_max=16, car_phases=1,
                 start_delay=40, meter_reset_lag=3, seed=1, start=dt.datetime(2026, 11, 26, 22, 0, 0),
                 meter_interval=0, charge_report='filtered', charge_delay=0):
        self.bp = yaml.load(open(path), Loader=_L)
        self.v1 = self.bp['action'][0]['variables']
        self.v2 = self.bp['action'][1]['variables']
        # input defaults, also from collapsible sections
        self.defaults = {}
        for k, v in self.bp['blueprint']['input'].items():
            if isinstance(v, dict) and 'input' in v:
                for k2, v2 in v['input'].items():
                    self.defaults[k2] = v2.get('default')
            elif isinstance(v, dict):
                self.defaults[k] = v.get('default')
        # template triggers (sustained_over, pause_deadline, ...) with their 'for'
        self.tpl_triggers = []
        for tr in self.bp['trigger']:
            if tr.get('platform') == 'template':
                tf = tr.get('for')
                if isinstance(tf, str) and tf.startswith('__in__'):
                    tf = self.defaults.get(tf[6:])
                secs = (tf.get('hours', 0) * 3600 + tf.get('minutes', 0) * 60 + tf.get('seconds', 0)) if isinstance(tf, dict) else 0
                self.tpl_triggers.append({'id': tr.get('id'), 'tpl': tr['value_template'], 'for': secs,
                                          'since': None, 'fired': False})
        self.trig_tpl = bool(self.tpl_triggers)
        self.trig_for = self.tpl_triggers[0]['for'] if self.tpl_triggers else 180
        self._tpl_cache = {}
        self.mode = self.bp.get('mode', 'single')
        self.env = Environment()
        self.env.filters['float'] = jfloat
        self.env.filters['int'] = jint
        self.cfg = dict(main_fuse=main_fuse, safe_buffer=safe_buffer, charger_fuse=charger_fuse,
                        charger_buffer=charger_buffer)
        self.target = target
        self.car_max = car_max; self.car_phases = car_phases; self.start_delay = start_delay
        self.meter_reset_lag = meter_reset_lag
        # sensor timing: meter sampled every meter_interval s (0 = instant);
        # charger power 'filtered' (2 min avg, every 60 s) or 'fast' (actual value after charge_delay s)
        self.meter_interval = meter_interval; self.charge_report = charge_report; self.charge_delay = charge_delay
        self.meter_total = None; self.next_meter = start; self.car_hist_t = []
        random.seed(seed)
        self.t = start
        self.limit = 0; self.updated_on = start - dt.timedelta(hours=2)
        self.car_on_since = None; self.car_a = 0.0
        self.car_full = False; self.smart_on = True; self.connected = True
        self.used = 0.0; self.used_reported = 0.0; self.hour_totals = []; self.hour_start = start
        self.charge_hist = []; self.reported_charge_w = 0.0; self.next_charge_report = start
        self.over_since = None; self.over_fired = False
        self.log = []; self.events = []; self.max_phase = 0.0; self.max_limit = 0
        self.unavailable_until = None
        self.mode_state = None; self.mode_changed_at = start - dt.timedelta(hours=3)
        self.house_fn = lambda t: (0.25, (1/3, 1/3, 1/3))

    # ---------- world ----------
    def car_state(self):
        if not self.connected:
            return 'disconnected'
        if self.car_full:
            return 'connected_finished'
        if self.car_a > 0:
            return 'connected_charging'
        return 'connected_requesting'

    def step_world(self, sec):
        # car follows limit after a start delay; stops immediately when limit < 6
        wants = self.connected and self.smart_on and not self.car_full
        if self.limit >= 6 and wants:
            if self.car_on_since is None:
                self.car_on_since = self.t
            if (self.t - self.car_on_since).total_seconds() >= self.start_delay:
                self.car_a = float(min(self.limit, self.car_max))
        else:
            self.car_on_since = None
            self.car_a = 0.0
        ms = self.car_state()
        if ms != self.mode_state:
            self.mode_state = ms
            self.mode_changed_at = self.t
        house_kw, split = self.house_fn(self.t)
        self.house_kw = house_kw
        car_kw = self.car_a * getattr(self,'car_v',0.235) * self.car_phases
        self.total_kw = house_kw + car_kw
        if self.meter_interval:
            if self.meter_total is None or self.t >= self.next_meter:
                self.meter_total = self.total_kw
                self.next_meter = self.t + dt.timedelta(seconds=self.meter_interval)
        else:
            self.meter_total = self.total_kw
        # phase currents (house split + car on L1, or all phases)
        ph = [house_kw * 1000 * s / 230 for s in split]
        if self.car_phases == 1:
            ph[0] += self.car_a
        else:
            ph = [p + self.car_a for p in ph]
        self.phase_a = ph
        if max(ph) > self.cfg['main_fuse']:
            self.fuse_over_s = getattr(self, 'fuse_over_s', 0) + sec
            if self.fuse_over_s > 30:
                self.max_phase = max(self.max_phase, max(ph))
        else:
            self.fuse_over_s = 0
            self.max_phase = max(self.max_phase, max(ph))
        # energy
        self.used += self.total_kw * sec / 3600
        # charge power reported by Zaptec cloud
        self.charge_hist.append(car_kw * 1000); self.charge_hist = self.charge_hist[-24:]
        self.car_hist_t.append((self.t, car_kw * 1000)); self.car_hist_t = self.car_hist_t[-200:]
        if self.charge_report == 'fast':
            old = [w for (tt, w) in self.car_hist_t if (self.t - tt).total_seconds() >= self.charge_delay]
            if old and self.t >= self.next_charge_report:
                self.reported_charge_w = old[-1]
        elif self.t >= self.next_charge_report:
            self.reported_charge_w = sum(self.charge_hist) / len(self.charge_hist)
            self.next_charge_report = self.t + dt.timedelta(seconds=60)

    def tick_clock(self, sec):
        prev = self.t
        self.t += dt.timedelta(seconds=sec)
        if self.t.hour != prev.hour:
            self.hour_totals.append((prev.replace(minute=0, second=0), round(self.used, 3)))
            self.used = 0.0
            self.reset_at = self.t + dt.timedelta(seconds=self.meter_reset_lag)
            self.stale_value = self.hour_totals[-1][1]

    def meter_value(self):
        if getattr(self, 'reset_at', None) and self.t < self.reset_at:
            return self.stale_value  # utility meter not reset yet
        return self.used

    # ---------- HA side ----------
    def states(self, e):
        if e == '__in__input_total_power':
            if self.unavailable_until and self.t < self.unavailable_until:
                return 'unavailable'
            return str(round(self.meter_total, 3))
        return {
            '__in__input_main_current_l1': str(round(self.phase_a[0], 1)),
            '__in__input_main_current_l2': str(round(self.phase_a[1], 1)),
            '__in__input_main_current_l3': str(round(self.phase_a[2], 1)),
            '__in__input_charge_power': str(round(self.reported_charge_w, 0)),
            '__in__input_energy_this_hour': str(round(self.meter_value(), 4)),
            '__in__input_peak_target': str(self.target),
            'number.avail': str(float(self.limit)),
            'sensor.mode': self.car_state(),
        }.get(e, 'unknown')

    def state_attr(self, e, a):
        if e == 'binary_sensor.inst' and a == 'updated_on':
            return self.updated_on.strftime('%Y-%m-%dT%H:%M:%S.%f')
        if a == 'unit_of_measurement':
            return {'__in__input_total_power': 'kW', '__in__input_charge_power': 'W'}.get(e)
        return None

    def globals(self):
        t = self.t
        utc = t - dt.timedelta(hours=1)  # Stockholm winter = UTC+1
        sim = self
        class _StateObj:
            def __init__(self, e):
                self.state = sim.states(e)
                # last_changed is timezone-aware UTC in Home Assistant
                self.last_changed = (sim.mode_changed_at - dt.timedelta(hours=1)).replace(tzinfo=dt.timezone.utc) \
                    if e == 'sensor.mode' else None
        class _States:
            def __call__(self, e): return sim.states(e)
            def __getitem__(self, e): return _StateObj(e)
        return dict(
            states=_States(), state_attr=self.state_attr,
            now=lambda: t, utcnow=lambda: utc.replace(tzinfo=dt.timezone.utc),  # aware, as in HA
            as_datetime=lambda s: dt.datetime.fromisoformat(s) if isinstance(s, str) else s,
            timedelta=dt.timedelta,
        )

    def render(self, tpl, ctx):
        key = str(tpl)
        t = self._tpl_cache.get(key)
        if t is None:
            t = self._tpl_cache[key] = self.env.from_string(key)
        return ha_parse(t.render(**ctx, **self.globals()))

    def input_vars(self):
        """Variables of the first action block that come straight from inputs (advanced settings)."""
        out = {}
        for k, v in self.v1.items():
            if isinstance(v, str) and v.startswith('__in__'):
                name = v[6:]
                if name in self.defaults and self.defaults[name] is not None:
                    out[k] = self.defaults[name]
        out.update(getattr(self, 'overrides', {}))
        return out

    def run_automation(self, trigger_id):
        # updated_on is stored in UTC naive in the Zaptec integration
        ctx = {
            '_main_current_l1': '__in__input_main_current_l1', '_main_current_l2': '__in__input_main_current_l2',
            '_main_current_l3': '__in__input_main_current_l3', '_main_fuse': self.cfg['main_fuse'],
            '_charger_fuse': self.cfg['charger_fuse'], '_safe_buffer': self.cfg['safe_buffer'],
            '_charger_safe_buffer': self.cfg['charger_buffer'],
            '_total_power': '__in__input_total_power', '_charge_power': '__in__input_charge_power',
            '_energy_hour': '__in__input_energy_this_hour', '_peak_target': '__in__input_peak_target',
            'my_device_id': 'dev', 'number_avail_curr': 'number.avail', 'sensor_charger_mode': 'sensor.mode',
            'binary_sensor_installation': 'binary_sensor.inst',
            'trigger': {'id': trigger_id},
        }
        for k, v in self.input_vars().items():
            ctx.setdefault(k, v)   # scenario settings (fuses) take precedence over defaults
        for k, tpl in self.v2.items():
            ctx[k] = self.render(tpl, ctx)
        new = int(str(ctx['new_limit']).split()[0])
        if new != int(float(self.limit)):
            self.log.append((self.t, self.limit, new, trigger_id, ctx))
            self.limit = new
            self.max_limit = max(self.max_limit, new)
            self.updated_on = self.t - dt.timedelta(hours=1) + dt.timedelta(seconds=3)
        return ctx

    def trigger_ctx(self):
        ctx = {}
        for k, v in (self.bp.get('trigger_variables') or {}).items():
            name = v[6:] if isinstance(v, str) and v.startswith('__in__') else None
            if name and name in self.defaults and self.defaults[name] is not None:
                ctx[k] = self.defaults[name]          # advanced setting -> its default
            else:
                ctx[k] = v                            # entity input -> entity id
        if getattr(self, 'trig_for_override', None) is not None:
            ctx['t_delay'] = {'seconds': self.trig_for_override}
        return ctx

    def trigger_true(self, tpl):
        return bool(self.render(tpl, self.trigger_ctx()))

    def run(self, minutes, events=None, step=5):
        """events: {minute_offset: callable(sim)}"""
        t0 = self.t; events = dict(events or {})
        self.step_world(0)
        while (self.t - t0).total_seconds() < minutes * 60:
            m = int((self.t - t0).total_seconds() // 60); s = int((self.t - t0).total_seconds())
            if s % 60 == 0 and m in events:
                events.pop(m)(self)
            # template triggers with 'for' (fire once when true for that long)
            for tr in self.tpl_triggers:
                need = self.trig_for_override if getattr(self, 'trig_for_override', None) is not None else tr['for']
                if self.trigger_true(tr['tpl']):
                    if tr['since'] is None:
                        tr['since'] = self.t; tr['fired'] = False
                    if not tr['fired'] and (self.t - tr['since']).total_seconds() >= need:
                        tr['fired'] = True
                        self.run_automation(tr['id'])   # mode: queued, never dropped
                else:
                    tr['since'] = None
            if self.t.second % 20 == 0:
                self.run_automation('tick')
            self.tick_clock(step)
            self.step_world(step)
        self.hour_totals.append((self.t.replace(minute=0, second=0), round(self.used, 3)))
        return self

    # ---------- checks ----------
    def report(self, name, target_ok=True):
        lines = [f'## {name}']
        flips = []
        for a, b in zip(self.log, self.log[1:]):
            gap = (b[0] - a[0]).total_seconds()
            if gap <= 60 and ((a[1] == 0 and a[2] >= 6 and b[2] == 0) or (a[1] >= 6 and a[2] == 0 and b[2] >= 6)):
                flips.append(f'{a[0]:%H:%M:%S} {a[1]}->{a[2]} then {b[0]:%H:%M:%S} ->{b[2]}')
        late_starts = []
        for i, (t, o, n, tr, ctx) in enumerate(self.log):
            if o == 0 and n >= 6 and t.minute >= 50 and not ctx.get('fresh_start'):
                late_starts.append(f'{t:%H:%M:%S} 0->{n}')
        bursts = []
        for a, b in zip(self.log, self.log[1:]):
            if b[2] < a[2] and a[2] > a[1] and (b[0] - a[0]).total_seconds() < 600 and a[3] == 'tick' and a[0].minute < 50:
                bursts.append(f'{a[0]:%H:%M} {a[1]}->{a[2]} lowered after {int((b[0]-a[0]).total_seconds()/60)} min')
        over = [f'{h:%H}:00 {v}' for h, v in self.hour_totals if v > self.target + 0.03]
        lines.append('changes: ' + ', '.join(f'{t:%H:%M:%S} {o}->{n}{" (S)" if tr != "tick" else ""}' for t, o, n, tr, _ in self.log))
        lines.append('hour totals: ' + ', '.join(f'{h:%H}:{v}' for h, v in self.hour_totals))
        lines.append(f'max limit {self.max_limit} A, max phase current {self.max_phase:.1f} A')
        problems = []
        if flips: problems.append('FLIPS: ' + '; '.join(flips))
        if late_starts: problems.append('START IN LAST 10 MIN: ' + '; '.join(late_starts))
        if bursts: problems.append('STEP UP LOWERED SOON: ' + '; '.join(bursts))
        if over and target_ok: problems.append('OVER TARGET: ' + ', '.join(over))
        if self.max_phase > self.cfg['main_fuse']: problems.append(f'MAIN FUSE EXCEEDED {self.max_phase:.1f} A')
        if self.max_limit > self.cfg['charger_fuse'] - self.cfg['charger_buffer']:
            problems.append(f'LIMIT ABOVE CHARGER FUSE: {self.max_limit} A')
        for t, e in self.events: problems.append(f'{t:%H:%M:%S} {e}')
        lines.append('PROBLEMS: ' + (' | '.join(problems) if problems else 'none'))
        return '\n'.join(lines), problems
