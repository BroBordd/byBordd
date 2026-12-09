# Feel free to kang - Solely by BrotherBoard
# Bug? Feedback? Telegram >> @BroBordd

"""
AnimTab v2.0 - Animated switches demo for the dev console

Big settings-style rows, each with an on/off switch that glides.

How it animates:
- A switch's state is a float 'v' that chases its target (0 or 1) with
  exponential smoothing, v += (target - v) * (1 - e^(-RATE*dt)). That is
  a lerp that is independent of frame rate.
- The knob stretches while it travels, and the colored fill grows behind
  it, so one float drives the whole switch.
- The 60 Hz ticker only runs while something is moving. Once every value
  settles the tab goes fully static, and static means clickable.
  (A refresh rebuilds all widgets, which kills a button's pressed state,
  so a click can't land mid-glide. Glides are ~0.3s so you won't notice.)
- Ticker has a lease: if refresh() stops being called (tab switched,
  console closed, plugin reloaded) it stops itself.
"""

from functools import partial
from math import exp
from babase import Plugin, app, apptime, AppTimer
from babase import DevConsoleTab as TAB, DevConsoleTabEntry as ENT

HZ = 60       # refresh requests per second while animating
LEASE = 0.5   # seconds without a refresh before the ticker gives up
RATE = 20.0   # lerp speed, higher = snappier
EPS = 0.003   # snap to target when closer than this

# name, subtitle, accent style, starts on
OPTS = (
    ('Lorem Ipsum', 'Pack my box with five dozen liquor jugs', 'purple_bright', True),
    ('Dolor Sit Amet', 'Sphinx of black quartz, judge my vow', 'blue_bright', True),
    ('Consectetur Adipiscing', 'The quick brown fox jumps over the lazy dog', 'yellow_bright', False),
    ('Elit Sed Do', 'Waltz, bad nymph, for quick jigs vex', 'red_bright', False),
    ('Eiusmod Tempor', 'How vexingly quick daft zebras jump', 'purple_bright', False),
    ('Incididunt Ut Labore', 'Bright vixens jump; dozy fowl quack', 'red_bright', True),
)



class Demo(TAB):
    def __init__(s):
        s.on = {o[0]: o[3] for o in OPTS}
        s.v = {k: float(x) for k, x in s.on.items()}
        s.bar = sum(s.on.values()) / len(OPTS)
        s._timer = None
        s._seen = 0.0

    # ---- engine ----

    def flip(s, k):
        s.on[k] = not s.on[k]
        s.request_refresh()

    def setall(s, val):
        for k in s.on:
            s.on[k] = val
        s.request_refresh()

    def _stop(s):
        s._timer = None

    def _tick(s):
        if apptime() - s._seen > LEASE:
            return s._stop()
        try:
            s.request_refresh()
        except Exception:  # console closed, request is refused
            s._stop()

    def step(s, dt):
        a = 1 - exp(-RATE * dt)
        busy = False
        goals = {k: float(x) for k, x in s.on.items()}
        goals['#bar'] = sum(s.on.values()) / len(s.on)
        s.v['#bar'] = s.bar
        for k, g in goals.items():
            d = g - s.v[k]
            if abs(d) < EPS:
                s.v[k] = g
            else:
                s.v[k] += d * a
                busy = True
        s.bar = s.v.pop('#bar')
        return busy

    def refresh(s):
        now = apptime()
        gap = now - s._seen
        s._seen = now
        # long gaps mean we were idle, don't let them make a huge lerp step
        busy = s.step(gap if 0 < gap < 0.1 else 1 / HZ)
        if busy and s._timer is None:
            s._timer = AppTimer(1 / HZ, s._tick, repeat=True)
        elif not busy:
            s._stop()
        s.draw()

    # ---- drawing ----

    def px(s, x, y, w, h, c, r=None):
        s.button(
            '', (x, y), (w, h), h_anchor='left', style=c,
            corner_radius=min(w, h) / 2 if r is None else r
        )

    def txt(s, t, x, y, scale=0.5, al='center', style='normal'):
        s.text(
            t, (x, y), h_anchor='left', h_align=al, v_align='center',
            scale=scale, style=style
        )

    def switch(s, x, y, w, h, v, col):
        s.px(x, y, w, h, 'black_bright')                     # off track
        if v > 0.01:
            fw = v * (w - h) + h * min(1.0, v * 4)           # on fill grows
            s.px(x, y, fw, h, col)
        kd = h - 8 * (h / 48)
        pad = (h - kd) / 2
        kw = kd * (1 + 1.6 * v * (1 - v))                    # stretch en route
        kx = x + pad + v * (w - 2 * pad - kw)
        s.px(kx, y + pad, kw, kd, 'white_bright')

    def draw(s):
        W, H = s.width, s.height
        n = len(OPTS)
        cols = 2 if W >= 700 else 1
        rows = -(-n // cols)
        M, G, TOP, FOOT = 10, 8, 40, 34
        rh = max(28, min(72, (H - TOP - FOOT - M) / rows - G))
        k = rh / 72
        cw = (W - 2 * M - (cols - 1) * G) / cols

        s.txt('Settings', M + 4, H - 21, 1.0, 'left')
        for i, (lab, val) in enumerate((('All off', False), ('All on', True))):
            s.button(
                lab, (W - M - 90 * (i + 1) - 6 * i, H - 36), (90, 30),
                h_anchor='left', label_scale=0.6, style='bright',
                call=partial(s.setall, val)
            )

        for i, (name, sub, col, _) in enumerate(OPTS):
            x = M + (i % cols) * (cw + G)
            y = H - TOP - (i // cols + 1) * rh - (i // cols) * G
            v = s.v[name]
            s.button(
                '', (x, y), (cw, rh), h_anchor='left', style='black',
                corner_radius=10 * k, call=partial(s.flip, name)
            )
            s.txt(name, x + 18 * k, y + rh * 0.64, 0.95 * k, 'left')
            s.txt(sub, x + 18 * k, y + rh * 0.27, 0.5 * k, 'left', 'faded')
            tw, th = 96 * k, min(48 * k, rh - 12)
            tx, ty = x + cw - tw - 18 * k, y + (rh - th) / 2
            s.txt(
                'ON' if v > 0.5 else 'OFF', tx - 12 * k, y + rh / 2, 0.6 * k,
                'right', 'normal' if v > 0.5 else 'faded'
            )
            s.switch(tx, ty, tw, th, v, col)

        s.px(M, M, W - 2 * M, 16, 'black_bright')            # master bar
        if s.bar > 0.01:
            s.px(M, M, max(16, (W - 2 * M) * s.bar), 16, 'blue_bright')
        s.txt(
            f'{sum(s.on.values())}/{n} enabled', W / 2, M + 8, 0.45
        )


# ba_meta require api 9
# ba_meta export babase.Plugin
class byBordd(Plugin):
    def __init__(s):
        C = Demo
        N = 'AnimTab'
        E = ENT(N, C)
        I = app.devconsole
        I.tabs = [_ for _ in I.tabs if _.name != N] + [E]
        I._tab_instances[N] = E.factory()
