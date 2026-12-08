# Copyright 2026 - byBordd
# Spazbox: a window with a big live scene full of spazzes you can poke and fling.
# Widgets (Widget, Button, Dropdown) are copied from bauiv1x, not imported.

"""
Spazbox

Opens a window at startup with a big SceneViewer holding a bunch of
randomly placed spazzes and a Shuffle button that rebuilds the scene.

Tap a spaz: runs the action picked in the dropdown on it.
Swipe anywhere: looks around (the camera turns).
Long-press a spaz (the finger ring shrinks, then a gun cocks and the
ring jiggles back), then swipe: grabs it, it follows your finger (even
up into the sky) until you let go, then it is flung with the swipe's
speed.
Analog (bottom left): flies the camera along wherever it is looking.

The scene is built the way bascenev1lib.characterviewer does it, and
the viewer is shown the way flashback.py does it (a character viewer
depiction whose live maker we hook).
"""

# ba_meta require api 9

import colorsys
import logging
import math
import random
from time import monotonic

import babase
import bauiv1 as bui
import bascenev1 as bs
from bascenev1 import _classicassets, _classicmapassets
from bauiv1 import _commonassets
from bacommon.depiction import (
    CharacterViewerDepiction,
    Depiction,
    DepictionTypeID,
)
from efro.dataclassio import dataclass_from_json, dataclass_to_json

KEY = 'spazbox'
MARK = '__spazbox__'

# Window layout (container units, origin bottom left).
VW, VH = 720, 405
WW = VW + 32
VX, VY = 16, 42
TBY = VY + VH + 12  # Toolbar bottom.
TBH = 40
TITLE_H = 36
HH = TBY + TBH + 12 + TITLE_H

# Scene.
STAND_HEIGHT = -0.58
CAM_POS = (0.0, 4.6, 11.0)
CAM_TGT = (0.0, -0.2, 0.0)
FOV = 40.0
ASP = VW / VH
FIELD_X = 5.5
FIELD_Z = 3.2
STEP = 0.008  # One physics step (seconds); impulses act for one step.

# Touch controls.
LONG_PRESS = 0.5  # Seconds of holding before a press is "armed".
RING = 44.0  # Finger ring diameter (container units).
RING_FADE = 0.18  # Ring fade in/out time.
RING_MIN = 0.55  # Ring size fraction reached at the end of a long press.
# Analog: sized like the vanilla joystick (base D, thumb D/2, travel 0.3 D).
PAD_D = 84.0
PAD_C = (VX + 18 + PAD_D / 2, VY + 18 + PAD_D / 2)
PAD_TRAVEL = 0.3 * PAD_D
PAD_SPEED = 8.0  # Camera units per second at full stick.
CAM_LIM = ((-45.0, 45.0), (-2.5, 45.0), (-45.0, 45.0))
# Sanity limits for a grabbed spaz (only there to stop runaway values).
GRAB_LIM = ((-60.0, 60.0), (-5.0, 60.0), (-60.0, 60.0))

ACTIONS = [
    'Damage',
    'Heal',
    'Freeze',
    'Shatter',
    'Blow up',
    'Kill',
    'Launch',
    'Celebrate',
    'Boxing gloves',
    'Recolor',
    'Surprise me',
]
COUNTS = [3, 5, 8, 12]


# --------------------------------------------------------------------
# Little vector helpers.
# --------------------------------------------------------------------


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vmul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vlen(a):
    return math.sqrt(vdot(a, a))


def vnorm(a):
    n = vlen(a) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def camera_basis(pos=CAM_POS, tgt=CAM_TGT):
    """Forward, right and up unit vectors for our camera."""
    f = vnorm(vsub(tgt, pos))
    r = vnorm((-f[2], 0.0, f[0]))
    u = vcross(r, f)
    return f, r, u


def screen_ray(x, y, pos=CAM_POS, tgt=CAM_TGT, fov=FOV, asp=ASP):
    """Unit direction of the ray through (x, y) (fractions, up is +y)."""
    f, r, u = camera_basis(pos, tgt)
    th = math.tan(math.radians(fov) / 2.0)
    nx = (x - 0.5) * 2.0 * th * asp
    ny = (y - 0.5) * 2.0 * th
    return vnorm(
        (
            f[0] + r[0] * nx + u[0] * ny,
            f[1] + r[1] * nx + u[1] * ny,
            f[2] + r[2] * nx + u[2] * ny,
        )
    )


def ray_point_dist(origin, direction, p):
    """(distance along the ray, distance off the ray) for a point."""
    v = vsub(p, origin)
    t = vdot(v, direction)
    if t <= 0.0:
        return t, vlen(v)
    off = vsub(v, vmul(direction, t))
    return t, vlen(off)


def random_colors():
    h = random.random()
    col = colorsys.hsv_to_rgb(h, random.uniform(0.55, 1.0), random.uniform(0.7, 1.0))
    hl = colorsys.hsv_to_rgb(
        (h + random.uniform(0.25, 0.6)) % 1.0,
        random.uniform(0.4, 1.0),
        random.uniform(0.7, 1.0),
    )
    return col, hl


# --------------------------------------------------------------------
# Widgets copied from bauiv1x (Widget, Button, Dropdown).
# --------------------------------------------------------------------


class Widget:
    """A bauiv1x Widget, used as subclass for all widgets."""

    def __init__(self):
        self.transitioning_out = False

    def __bool__(self):
        return self.root.exists() and not self.parent.transitioning_out

    def exists(self):
        return bool(self)

    @staticmethod
    def lerp(a, b, t):
        return a + (b - a) * t

    @staticmethod
    def ease_out(t):
        return 1 - (1 - t) ** 3


class Button(Widget):
    """A bordered button (border is the main size, button sits inset)."""

    def __init__(
        self,
        parent,
        size=(200, 60),
        position=(0, 0),
        label='',
        border_ratio=(0.07, 0.13),
        color=(0, 0, 0),
        textcolor=(1, 1, 1),
        on_activate_call=None,
        border_color=None,
    ):
        bx = size[0] / (1 + border_ratio[0] * 2)
        by = size[1] / (1 + border_ratio[1] * 2)
        pad_x = (size[0] - bx) / 2
        pad_y = (size[1] - by) / 2
        super().__init__()
        self.parent = parent
        self.size = size
        self.position = position
        self.label = label
        self.border_color = border_color or textcolor
        self.color = color
        self.textcolor = textcolor
        self.root = bui.containerwidget(
            parent=parent, size=size, position=position, background=False
        )
        self.border = bui.imagewidget(
            parent=self.root,
            size=size,
            position=(0, 0),
            texture=bui.gettexture('white'),
            color=self.border_color,
        )
        self.button = bui.buttonwidget(
            parent=self.root,
            size=(bx, by),
            position=(pad_x, pad_y),
            label=label,
            enable_sound=False,
            texture=bui.gettexture('white'),
            color=color,
            textcolor=textcolor,
            on_activate_call=on_activate_call,
        )

    def delete(self):
        self.root.delete()


class Dropdown(Widget):
    """A pop-out selection menu with live overlay."""

    def __init__(
        self,
        parent,
        choices,
        selected_index=0,
        position=(0, 0),
        size=(300, 40),
        color=(1.0, 1.0, 1.0),
        textcolor=(0.1, 0.1, 0.1),
        accent_color=(0.0, 0.47, 0.84),
        on_value_change=None,
    ):
        super().__init__()
        self.parent = parent
        self.choices = choices or ['']
        self.selected_index = max(0, min(selected_index, len(self.choices) - 1))
        self.position = position
        self.size = size
        self.color = color
        self.textcolor = textcolor
        self.accent_color = accent_color
        self.on_value_change = on_value_change

        self.is_open = False
        self.anim_t = 0.0
        self.anim_timer = None
        self.flyout = None

        self.border_col = (0.65, 0.65, 0.65)
        self.border_thick = 1.2
        self.item_h = max(28.0, size[1] * 0.9)
        self.total_menu_h = self.item_h * len(self.choices)

        self.root = bui.containerwidget(
            parent=parent, size=size, background=False, position=position
        )
        self.header_border = bui.imagewidget(
            parent=self.root,
            texture=bui.gettexture('white'),
            size=size,
            position=(0, 0),
            color=self.border_col,
        )
        self.header_bg = bui.imagewidget(
            parent=self.root,
            texture=bui.gettexture('white'),
            size=(size[0] - self.border_thick * 2, size[1] - self.border_thick * 2),
            position=(self.border_thick, self.border_thick),
            color=self.color,
        )
        self.header_accent_line = bui.imagewidget(
            parent=self.root,
            texture=bui.gettexture('white'),
            size=(size[0], 2.0),
            position=(0, 0),
            color=self.border_col,
        )
        self.header_label = bui.textwidget(
            parent=self.root,
            position=(14, 0),
            size=(size[0] - 50, size[1]),
            text=self.choices[self.selected_index],
            v_align='center',
            h_align='left',
            color=self.textcolor,
            maxwidth=size[0] - 50,
        )
        self.header_arrow = bui.textwidget(
            parent=self.root,
            position=(size[0] - 32, 0),
            size=(24, size[1]),
            text=bui.SpecialChar.DOWN_ARROW.value,
            color=(0.3, 0.3, 0.3),
            scale=0.75,
            v_align='center',
            h_align='center',
        )
        self.header_btn = bui.buttonwidget(
            parent=self.root,
            texture=bui.gettexture('empty'),
            enable_sound=False,
            label='',
            size=size,
            position=(0, 0),
            on_activate_call=self.toggle,
        )

        self.item_bgs = []
        self.item_bars = []
        self.item_texts = []
        self.item_btns = []

        self.life_timer = bui.AppTimer(
            0.01, lambda: (not self and self.delete(hard=False)), repeat=True
        )

    @staticmethod
    def lerp_col(a, b, t):
        return tuple(Widget.lerp(a[i], b[i], t) for i in range(3))

    def build_flyout(self):
        self.kill_flyout()
        flyout_pos = (self.position[0], self.position[1] - self.total_menu_h)
        self.flyout = bui.containerwidget(
            parent=self.parent,
            size=(self.size[0], self.total_menu_h),
            position=flyout_pos,
            background=False,
        )
        self.menu_border = bui.imagewidget(
            parent=self.flyout,
            texture=bui.gettexture('white'),
            size=(self.size[0], 0),
            position=(0, self.total_menu_h),
            color=self.border_col,
            opacity=0.0,
        )
        self.menu_bg = bui.imagewidget(
            parent=self.flyout,
            texture=bui.gettexture('white'),
            size=(self.size[0] - self.border_thick * 2, 0),
            position=(self.border_thick, self.total_menu_h),
            color=self.color,
            opacity=0.0,
        )
        self.item_bgs = []
        self.item_bars = []
        self.item_texts = []
        self.item_btns = []
        for i, text in enumerate(self.choices):
            item_y = self.total_menu_h - (i + 1) * self.item_h
            tint = bui.imagewidget(
                parent=self.flyout,
                texture=bui.gettexture('white'),
                size=(self.size[0] - self.border_thick * 2, self.item_h),
                position=(self.border_thick, item_y),
                color=(0.88, 0.88, 0.88),
                opacity=0.0,
            )
            self.item_bgs.append(tint)
            bar = bui.imagewidget(
                parent=self.flyout,
                texture=bui.gettexture('white'),
                size=(3.5, self.item_h * 0.55),
                position=(self.border_thick + 2, item_y + self.item_h * 0.225),
                color=self.accent_color,
                opacity=0.0,
            )
            self.item_bars.append(bar)
            txt = bui.textwidget(
                parent=self.flyout,
                position=(16, item_y),
                size=(self.size[0] - 32, self.item_h),
                text=text,
                v_align='center',
                h_align='left',
                color=(*self.textcolor, 0.0),
                maxwidth=self.size[0] - 32,
            )
            self.item_texts.append(txt)
            btn = bui.buttonwidget(
                parent=self.flyout,
                texture=bui.gettexture('empty'),
                enable_sound=False,
                label='',
                size=(self.size[0], self.item_h),
                position=(0, item_y),
                on_activate_call=bui.CallPartial(self.select, i),
            )
            self.item_btns.append(btn)

    def kill_flyout(self):
        if self.flyout and self.flyout.exists():
            self.flyout.delete()
        self.flyout = None
        self.item_bgs = []
        self.item_bars = []
        self.item_texts = []
        self.item_btns = []

    def toggle(self):
        bui.getsound('deek').play()
        self.is_open = not self.is_open
        if self.is_open and (self.flyout is None or not self.flyout.exists()):
            self.build_flyout()
        self.anim_start = self.anim_t
        self.anim_end = 1.0 if self.is_open else 0.0
        self.anim_fire()

    def select(self, index):
        if not self.is_open or self.transitioning_out:
            return
        bui.getsound('deek').play()
        self.selected_index = index
        bui.textwidget(self.header_label, text=self.choices[index])
        if self.on_value_change:
            self.on_value_change(index, self.choices[index])
        self.toggle()

    def anim_fire(self):
        self.anim_duration = 10
        self.anim_indx = 0
        self.anim_timer = bui.AppTimer(1 / 60, self.anim_step, repeat=True)

    def anim_step(self):
        if not self:
            return
        self.anim_indx += 1
        if self.anim_indx > self.anim_duration:
            self.anim_timer = None
            self.anim_t = self.anim_end
            self.anim_apply()
            if not self.is_open:
                self.kill_flyout()
            return
        t = self.anim_indx / self.anim_duration
        self.anim_t = self.lerp(self.anim_start, self.anim_end, self.ease_out(t))
        self.anim_apply()

    def anim_apply(self):
        accent_col = self.lerp_col(self.border_col, self.accent_color, self.anim_t)
        bui.imagewidget(self.header_accent_line, color=accent_col)
        if not self.flyout or not self.flyout.exists():
            return
        curr_h = self.total_menu_h * self.anim_t
        bg_y = self.total_menu_h - curr_h
        bui.imagewidget(
            self.menu_border,
            size=(self.size[0], curr_h),
            position=(0, bg_y),
            opacity=self.anim_t,
        )
        bui.imagewidget(
            self.menu_bg,
            size=(
                self.size[0] - self.border_thick * 2,
                max(0.0, curr_h - self.border_thick),
            ),
            position=(self.border_thick, bg_y),
            opacity=self.anim_t,
        )
        for i in range(len(self.choices)):
            item_threshold = (i + 0.2) * self.item_h
            if curr_h > item_threshold:
                fade = min(1.0, (curr_h - item_threshold) / (self.item_h * 0.8))
            else:
                fade = 0.0
            alpha = fade * self.anim_t
            bui.textwidget(self.item_texts[i], color=(*self.textcolor, alpha))
            if i == self.selected_index:
                bui.imagewidget(self.item_bgs[i], opacity=alpha * 0.45)
                bui.imagewidget(self.item_bars[i], opacity=alpha)
            else:
                bui.imagewidget(self.item_bgs[i], opacity=0.0)
                bui.imagewidget(self.item_bars[i], opacity=0.0)

    def delete(self, hard=True):
        self.anim_timer = None
        self.life_timer = None
        if not hard:
            return
        self.kill_flyout()
        self.root.delete()


# --------------------------------------------------------------------
# The viewer: a little scene full of spazzes.
# --------------------------------------------------------------------


class SpazViewer(bui.Viewer):
    """A scene of spazzes you can tap and fling."""

    GRAB_PX = 8.0  # Movement (container units) before a press is a swipe.
    PICK_RADIUS = 0.62
    HOLD_HEIGHT = 1.08  # Where a spaz holds things above its torso.

    def __init__(self):
        self.sv = bs.SceneViewer(256, 256)
        self.spazzes = []
        self.count = 8
        self.action = 0
        self.on_status = None
        self.rest_y = None
        self.press = None
        self.grab = None
        self.finger = (0.5, 0.5)
        self.timer = None
        self.rest_timer = None
        self.dead = False
        self.last_check = 0.0
        # Camera: current (cp, ct) chase the goals (gp, gt).
        self.cp, self.ct = list(CAM_POS), list(CAM_TGT)
        self.gp, self.gt = list(CAM_POS), list(CAM_TGT)
        # UI overlay (finger ring, analog) lives in the window's root.
        self.root = None
        self.ring = None
        self.pad = None
        self.pad_base = None
        self.pad_thumb = None
        self.ui_timer = None
        self._ui_err = False
        self.looks = {}
        self.bad_skins = set()

        with self.sv.context:
            self._build_scene()
        self._put_camera()
        try:
            self.sv.set_sound(True, volume=0.5, pan_scale=1.0)
        except Exception:
            logging.exception('spazbox: set_sound failed')
        self.shuffle(announce=False)
        with self.sv.context:
            self.timer = bs.Timer(
                1.0 / 60.0, bui.WeakCallStrict(self._tick), repeat=True
            )
        # UI side (camera, ring, analog) runs on a real-time app timer.
        self.ui_timer = babase.AppTimer(
            1.0 / 60.0, bui.WeakCallStrict(self._ui_tick), repeat=True
        )

    # -- Viewer API ---------------------------------------------------

    @property
    def source(self):
        return self.sv.source

    def shutdown(self):
        self.dead = True
        self.timer = None
        self.ui_timer = None
        self.rest_timer = None
        self.pad = None
        self._ring_kill()
        for w in (self.pad_base, self.pad_thumb):
            try:
                if w is not None and w.exists():
                    w.delete()
            except Exception:
                pass
        self.pad_base = self.pad_thumb = None
        self.root = None
        self.grab = None
        self.press = None
        self.spazzes = []
        self.on_status = None
        self.sv.shutdown()

    def wants_presses(self):
        return True

    # -- Scene --------------------------------------------------------

    def _build_scene(self):
        gnode = bs.newnode('globals')
        self.globals = gnode
        gnode.tint = (1.3, 1.2, 1.0)
        gnode.ambient_color = (1.3, 1.2, 1.0)
        gnode.vignette_outer = (0.57, 0.57, 0.57)
        gnode.vignette_inner = (0.9, 0.9, 0.9)

        footing = bs.Material()
        self.roller_mat = bs.Material()
        self.spaz_mat = bs.Material()
        for mat in (self.roller_mat, self.spaz_mat):
            mat.add_actions(
                conditions=('they_have_material', footing),
                actions=(
                    ('message', 'our_node', 'at_connect', 'footing', 1),
                    ('message', 'our_node', 'at_disconnect', 'footing', -1),
                ),
            )
        self.footing = footing
        foot_impacts = (
            _classicassets.audio.foot_impact01.get(),
            _classicassets.audio.foot_impact02.get(),
            _classicassets.audio.foot_impact03.get(),
        )
        self.roller_mat.add_actions(
            conditions=('they_have_material', footing),
            actions=(
                ('impact_sound', foot_impacts, 1, 0.2),
                ('skid_sound', _classicassets.audio.skid01.get(), 20, 0.3),
                ('roll_sound', _classicassets.audio.scamper01.get(), 20, 3.0),
            ),
        )
        gravel_skid = _classicassets.audio.gravel_skid.get()
        self.spaz_mat.add_actions(
            conditions=('they_have_material', footing),
            actions=(
                ('impact_sound', foot_impacts, 20, 6),
                ('skid_sound', gravel_skid, 2.0, 1),
                ('roll_sound', gravel_skid, 2.0, 1),
            ),
        )
        self.terrain = bs.newnode(
            'terrain',
            attrs={
                'mesh': _classicmapassets.meshes.football_stadium.get(),
                'collision_mesh': (
                    _classicmapassets.meshes
                ).football_stadium_collide.get(),
                'color_texture': (
                    _classicmapassets.textures.football_stadium.get()
                ),
                'materials': [footing],
            },
        )
        # Material for the invisible prop spazzes get held up by: it
        # collides with nothing.
        self.ghost_mat = bs.Material()
        self.ghost_mat.add_actions(actions=('modify_part_collision', 'collide', False))
        self.spaz_def = bs.SpazDef('{}')

    # -- Spazzes ------------------------------------------------------

    def say(self, text):
        cb = self.on_status
        if cb is not None:
            try:
                # UI calls need an empty context, but we're often called
                # from inside the scene viewer's context.
                with babase.ContextRef.empty():
                    cb(text)
            except Exception:
                logging.exception('spazbox: status failed')

    def free_spot(self):
        best, best_d = None, -1.0
        others = []
        for sp in self.spazzes:
            try:
                p = sp['n'].position
                others.append((p[0], p[2]))
            except Exception:
                pass
        for _ in range(30):
            x = random.uniform(-FIELD_X, FIELD_X)
            z = random.uniform(-FIELD_Z, FIELD_Z)
            d = min(
                (math.hypot(x - ox, z - oz) for ox, oz in others), default=99.0
            )
            if d > best_d:
                best, best_d = (x, z), d
            if d > 1.5:
                break
        return best

    def _skin(self):
        """A random skin as spaz node attrs: (name, attrs).

        Inside our context. Builtin characters give a spaz def; older
        piece-by-piece appearances (mods') give explicit media + style.
        """
        classic = bs.app.classic
        names = [n for n in classic.spaz_appearances if n not in self.bad_skins]
        random.shuffle(names)
        for name in names[:4]:
            try:
                look = self.looks.get(name)
                if look is None:
                    a = classic.spaz_appearances[name]
                    if a.character is not None:
                        look = {'spaz_def': a.character.get_spaz_def()}
                    else:
                        from bascenev1lib.actor import spazappearance as sa

                        look = {
                            'color_texture': sa.scene_texture(a.color_texture),
                            'color_mask_texture': sa.scene_texture(
                                a.color_mask_texture
                            ),
                            'head_mesh': sa.scene_mesh(a.head_mesh),
                            'torso_mesh': sa.scene_mesh(a.torso_mesh),
                            'pelvis_mesh': sa.scene_mesh(a.pelvis_mesh),
                            'upper_arm_mesh': sa.scene_mesh(a.upper_arm_mesh),
                            'forearm_mesh': sa.scene_mesh(a.forearm_mesh),
                            'hand_mesh': sa.scene_mesh(a.hand_mesh),
                            'upper_leg_mesh': sa.scene_mesh(a.upper_leg_mesh),
                            'lower_leg_mesh': sa.scene_mesh(a.lower_leg_mesh),
                            'toes_mesh': sa.scene_mesh(a.toes_mesh),
                            'jump_sounds': [
                                sa.scene_sound(x) for x in a.jump_sounds
                            ],
                            'attack_sounds': [
                                sa.scene_sound(x) for x in a.attack_sounds
                            ],
                            'impact_sounds': [
                                sa.scene_sound(x) for x in a.impact_sounds
                            ],
                            'death_sounds': [
                                sa.scene_sound(x) for x in a.death_sounds
                            ],
                            'pickup_sounds': [
                                sa.scene_sound(x) for x in a.pickup_sounds
                            ],
                            'fall_sounds': [
                                sa.scene_sound(x) for x in a.fall_sounds
                            ],
                            'style': a.style,
                        }
                    self.looks[name] = look
                return name, look
            except Exception:
                logging.exception('spazbox: skin %s failed', name)
                self.bad_skins.add(name)
        return None, {'spaz_def': self.spaz_def}

    def spawn(self, drop=0.0):
        """Make one spaz at a free spot (inside our context)."""
        x, z = self.free_spot()
        col, hl = random_colors()
        base = {
            'behavior_version': 2,
            'materials': [self.spaz_mat],
            'roller_materials': [self.roller_mat],
            'is_area_of_interest': False,
        }
        skin, look = self._skin()
        attrs = {**base, **look, 'color': col, 'highlight': hl}
        if 'spaz_def' in look:
            attrs['use_spaz_def_color'] = False
            attrs['use_spaz_def_highlight'] = False
        try:
            node = bs.newnode('spaz', attrs=attrs)
        except Exception:
            logging.exception('spazbox: skin %s spawn failed, default', skin)
            skin = None
            node = bs.newnode(
                'spaz',
                attrs={
                    **base,
                    'spaz_def': self.spaz_def,
                    'use_spaz_def_color': True,
                    'use_spaz_def_highlight': True,
                },
            )
        ang = random.uniform(-45.0, 45.0)
        node.handlemessage('stand', x, STAND_HEIGHT + drop, z, ang)
        sp = {
            'n': node,
            'ang': ang,
            'hurt': 0.0,
            'gloves': False,
            'dying': False,
            'skin': skin,
            'id': random.randrange(1 << 30),
        }
        self.spazzes.append(sp)
        return sp

    def shuffle(self, announce=True):
        """Throw away the scene's spazzes and make new ones."""
        if self.dead:
            return
        self.release(fling=False)
        self.press = None
        with self.sv.context:
            for sp in self.spazzes:
                try:
                    sp['n'].delete(ignore_missing=True)
                except Exception:
                    pass
            self.spazzes = []
            for _ in range(self.count):
                self.spawn(drop=random.uniform(0.0, 1.5))
            self.rest_y = None
            self.rest_timer = bs.Timer(
                2.2, bui.WeakCallStrict(self._measure_rest)
            )
        if announce:
            self.say(f'Shuffled {self.count} spazzes.')

    def set_count(self, n):
        self.count = n
        self.shuffle()

    def _measure_rest(self):
        ys = []
        for sp in self.spazzes:
            try:
                ys.append(sp['n'].position_center[1])
            except Exception:
                pass
        if ys:
            ys.sort()
            self.rest_y = ys[len(ys) // 2]

    def _tick(self):
        if self.dead:
            return
        g = self.grab
        if g is not None:
            try:
                self._grab_step(g)
            except Exception:
                logging.exception('spazbox: grab step failed')
                self.grab = None
        now = monotonic()
        if now - self.last_check > 0.5:
            self.last_check = now
            self._upkeep()

    def _upkeep(self):
        """Drop dead nodes, rescue lost spazzes, keep the head count."""
        for sp in list(self.spazzes):
            n = sp['n']
            if not n.exists():
                self.spazzes.remove(sp)
                continue
            if sp['dying'] or sp is (self.grab or {}).get('sp'):
                continue
            try:
                p = n.position
            except Exception:
                continue
            if p[1] < -6.0 or math.hypot(p[0], p[2]) > 24.0:
                n.delete(ignore_missing=True)
                self.spazzes.remove(sp)
        while len(self.spazzes) < self.count and not self._has_dying():
            self.spawn(drop=2.5)

    def _has_dying(self):
        return any(sp['dying'] for sp in self.spazzes)

    def _center(self, sp):
        try:
            return tuple(sp['n'].position_center)
        except Exception:
            return None

    # -- Picking ------------------------------------------------------

    def pick(self, x, y):
        """The spaz standing under a screen point, if any."""
        cp, ct = tuple(self.cp), tuple(self.ct)
        d = screen_ray(x, y, cp, ct)
        best, best_t = None, 1e9
        with self.sv.context:
            for sp in self.spazzes:
                if sp['dying'] or not sp['n'].exists():
                    continue
                c = self._center(sp)
                if c is None:
                    continue
                # Head, torso and legs along the spaz's height.
                for dy in (0.45, 0.0, -0.4):
                    t, off = ray_point_dist(cp, d, (c[0], c[1] + dy, c[2]))
                    if t > 0.0 and off < self.PICK_RADIUS and t < best_t:
                        best, best_t = sp, t
        return best

    # -- Input --------------------------------------------------------

    def handle_press(self, x, y):
        try:
            if self.grab is not None:
                return
            cx, cy = VX + x * VW, VY + y * VH
            if self._in_pad(cx, cy):
                self.press = None
                self.pad = {'x': 0.0, 'y': 0.0}
                self._pad_set(cx, cy)
                return
            self.finger = (x, y)
            sp = self.pick(x, y)
            d = vsub(tuple(self.gt), tuple(self.gp))
            dist = vlen(d) or 1.0
            self.press = {
                'x': x,
                'y': y,
                't': monotonic(),
                'sp': sp,
                'hold': sp is not None,
                'moved': False,
                'armed': False,
                'cam': False,
                'dist': dist,
                'yaw': math.atan2(d[0], d[2]),
                'pitch': math.asin(max(-1.0, min(1.0, d[1] / dist))),
            }
            self._ring_down(x, y)
        except Exception:
            logging.exception('spazbox: press failed')

    def handle_drag(self, x, y):
        try:
            if self.pad is not None:
                self._pad_set(VX + x * VW, VY + y * VH)
                return
            self.finger = (x, y)
            self._ring_move(x, y)
            pr = self.press
            if pr is None or self.grab is not None:
                return
            if not pr['moved']:
                dx = (x - pr['x']) * VW
                dy = (y - pr['y']) * VH
                if dx * dx + dy * dy < self.GRAB_PX * self.GRAB_PX:
                    return
                pr['moved'] = True
                if pr['armed'] and pr['sp'] is not None:
                    self._begin_grab(pr['sp'], pr['x'], pr['y'])
                    return
                pr['cam'] = True
            if pr['cam']:
                self._look_drag(pr, x, y)
        except Exception:
            logging.exception('spazbox: drag failed')

    def handle_release(self):
        try:
            if self.pad is not None:
                self.pad = None
                self._pad_draw()
                return
            pr, self.press = self.press, None
            self._ring_up()
            if self.grab is not None:
                self.release(fling=True)
                return
            if pr is None or pr['moved'] or pr['armed']:
                return
            if pr['sp'] is None:
                self.say('Nothing there. Tap a spaz, or swipe to look around.')
                return
            self.do_action(pr['sp'], self.action)
        except Exception:
            logging.exception('spazbox: release failed')

    # -- Camera -------------------------------------------------------

    def _put_camera(self):
        try:
            self.sv.set_camera(
                position=tuple(self.cp),
                target=tuple(self.ct),
                field_of_view=FOV,
                near_clip=0.5,
                far_clip=120.0,
                min_horizontal_field_of_view=20.0,
            )
        except Exception:
            logging.exception('spazbox: set_camera failed')

    def _look_drag(self, pr, x, y):
        """Turn the camera (flashback style: the goal target orbits)."""
        dx, dy = x - pr['x'], y - pr['y']
        hf = 2 * math.atan2(math.tan(math.radians(FOV) / 2) * ASP, 1.0)
        vf = math.radians(FOV)
        yaw = pr['yaw'] + dx * hf
        pitch = max(-1.4, min(1.4, pr['pitch'] - dy * vf))
        d = pr['dist']
        self.gt = [
            self.gp[0] + d * math.sin(yaw) * math.cos(pitch),
            self.gp[1] + d * math.sin(pitch),
            self.gp[2] + d * math.cos(yaw) * math.cos(pitch),
        ]

    def _cam_step(self):
        moved = False
        for cur, goal in ((self.cp, self.gp), (self.ct, self.gt)):
            for i in range(3):
                d = goal[i] - cur[i]
                if abs(d) > 1e-4:
                    cur[i] += d * 0.18
                    moved = True
        if moved:
            self._put_camera()

    # -- Analog -------------------------------------------------------

    @staticmethod
    def _in_pad(cx, cy):
        return math.hypot(cx - PAD_C[0], cy - PAD_C[1]) <= PAD_D / 2 + 4.0

    def _pad_set(self, cx, cy):
        """Stick value (-1..1 each way, up is +y) from a touch point."""
        sx = (cx - PAD_C[0]) / PAD_TRAVEL
        sy = (cy - PAD_C[1]) / PAD_TRAVEL
        n = math.hypot(sx, sy)
        if n > 1.0:
            sx, sy = sx / n, sy / n
        self.pad['x'], self.pad['y'] = sx, sy
        self._pad_draw()

    def _pad_draw(self):
        w = self.pad_thumb
        if w is None or not w.exists():
            return
        sx, sy = (self.pad['x'], self.pad['y']) if self.pad else (0.0, 0.0)
        r = PAD_D / 4
        bui.imagewidget(
            edit=w,
            position=(
                PAD_C[0] + sx * PAD_TRAVEL - r,
                PAD_C[1] + sy * PAD_TRAVEL - r,
            ),
        )

    def _pad_step(self):
        pad = self.pad
        if pad is None:
            return
        sx, sy = pad['x'], pad['y']
        if sx * sx + sy * sy < 1e-4:
            return
        # Fly along where the camera is looking (any direction, up and
        # down included); the goals move together like flashback's
        # tap-to-travel, and the camera chases them.
        f = vnorm(vsub(tuple(self.gt), tuple(self.gp)))
        r = vnorm((-f[2], 0.0, f[0]))
        k = PAD_SPEED / 60.0
        mv = vadd(vmul(f, sy * k), vmul(r, sx * k))
        new = [
            min(max(self.gp[i] + mv[i], CAM_LIM[i][0]), CAM_LIM[i][1])
            for i in range(3)
        ]
        got = [new[i] - self.gp[i] for i in range(3)]
        self.gp = new
        self.gt = [self.gt[i] + got[i] for i in range(3)]

    def attach_ui(self, root):
        """Called by the window: draws the analog into its container."""
        self.root = root
        tex = bui.gettexture('circle')
        # Vanilla joystick look: purple base and black thumb, both 0.35.
        self.pad_base = bui.imagewidget(
            parent=root,
            texture=tex,
            position=(PAD_C[0] - PAD_D / 2, PAD_C[1] - PAD_D / 2),
            size=(PAD_D, PAD_D),
            color=(0.5, 0.3, 0.8),
            opacity=0.35,
        )
        self.pad_thumb = bui.imagewidget(
            parent=root,
            texture=tex,
            position=(PAD_C[0] - PAD_D / 4, PAD_C[1] - PAD_D / 4),
            size=(PAD_D / 2, PAD_D / 2),
            color=(0.0, 0.0, 0.0),
            opacity=0.35,
        )

    # -- Finger ring + long press --------------------------------------

    def _ring_down(self, x, y):
        c = (VX + min(max(x, 0.0), 1.0) * VW, VY + min(max(y, 0.0), 1.0) * VH)
        r = self.ring
        if r is None:
            self.ring = {
                'c': list(c), 'g': c, 'a': 0.0, 'd': 1,
                'w': None, 's': 1.0, 'v': 0.0, 'spring': False,
            }
        else:
            r.update(g=c, d=1, s=1.0, v=0.0, spring=False)

    def _ring_move(self, x, y):
        r = self.ring
        if r is not None and r['d'] > 0:
            r['g'] = (
                VX + min(max(x, 0.0), 1.0) * VW,
                VY + min(max(y, 0.0), 1.0) * VH,
            )

    def _ring_up(self):
        if self.ring is not None:
            self.ring['d'] = -1

    def _ring_kill(self):
        r, self.ring = self.ring, None
        w = r and r['w']
        if w is not None and w.exists():
            w.delete()

    def _arm(self, pr):
        """The long press completed: cock the gun, jiggle the ring."""
        pr['armed'] = True
        try:
            _commonassets.audio.gun_cocking.get().play()
        except Exception:
            try:
                bui.getsound('gunCocking').play()
            except Exception:
                pass
        if self.ring is not None:
            self.ring['spring'] = True
            self.ring['v'] = 0.0
        self.say('Locked on. Swipe to grab it.')

    def _long_check(self):
        pr = self.press
        if (
            pr is not None
            and pr['hold']
            and not pr['moved']
            and not pr['armed']
            and self.grab is None
            and monotonic() - pr['t'] >= LONG_PRESS
        ):
            self._arm(pr)

    def _ring_step(self):
        r = self.ring
        if r is None:
            return
        if self.root is None or not self.root.exists():
            self._ring_kill()
            return
        r['a'] = min(1.0, max(0.0, r['a'] + r['d'] / 60.0 / RING_FADE))
        if r['d'] < 0 and r['a'] <= 0.0:
            self._ring_kill()
            return
        c, g = r['c'], r['g']
        c[0] += (g[0] - c[0]) * 0.35
        c[1] += (g[1] - c[1]) * 0.35
        pr = self.press
        if r['spring']:
            # Overshoot and settle back to full size.
            r['v'] = (r['v'] + (1.0 - r['s']) * 0.16) * 0.8
            r['s'] += r['v']
        elif (
            r['d'] > 0
            and pr is not None
            and pr['hold']
            and not pr['moved']
            and not pr['armed']
        ):
            # Slowly shrink in while the long press builds up.
            p = min(1.0, (monotonic() - pr['t']) / LONG_PRESS)
            e = p * p * (3.0 - 2.0 * p)
            r['s'] += (1.0 - (1.0 - RING_MIN) * e - r['s']) * 0.35
        else:
            r['s'] += (1.0 - r['s']) * 0.25
        e = 1.0 - (1.0 - r['a']) ** 3
        sz = RING * r['s'] * (1.3 - 0.3 * e)
        pos = (c[0] - sz / 2, c[1] - sz / 2)
        w = r['w']
        if w is not None and w.exists():
            bui.imagewidget(
                edit=w, position=pos, size=(sz, sz), opacity=0.9 * e
            )
        else:
            r['w'] = bui.imagewidget(
                parent=self.root,
                texture=bui.gettexture('circleOutline'),
                position=pos,
                size=(sz, sz),
                color=(1.0, 1.0, 1.0),
                opacity=0.9 * e,
            )

    def _ui_tick(self):
        if self.dead:
            return
        try:
            self._long_check()
            self._pad_step()
            self._cam_step()
            self._ring_step()
        except Exception:
            if not self._ui_err:
                self._ui_err = True
                logging.exception('spazbox: ui tick failed')

    # -- Grabbing -----------------------------------------------------

    def _drag_point(self, x, y, anchor, ground_y):
        """World point under the finger, from the camera as it is right now.

        Standard unprojection: cast a ray from the live camera through
        the finger and intersect it with a drag plane. The plane faces
        the camera and passes through the grabbed spot (the anchor, a
        world point), so the spaz tracks the finger exactly in screen
        space. The ground is solid, though: if the ray meets the ground
        plane before the drag plane, the point rides along the ground
        instead, so dragging down the screen slides the spaz toward the
        camera instead of pushing it into the floor and stalling.
        """
        x = min(max(x, -0.5), 1.5)
        y = min(max(y, -0.5), 1.5)
        cp, ct = tuple(self.cp), tuple(self.ct)
        d = screen_ray(x, y, cp, ct)
        f = camera_basis(cp, ct)[0]
        # Distance along the ray to the camera-facing plane (never closer
        # than the near clip, so flying past it can't flip the mapping).
        t = max(0.5, vdot(vsub(anchor, cp), f)) / max(1e-3, vdot(d, f))
        if d[1] < -1e-4:
            tg = (ground_y - cp[1]) / d[1]
            if 0.0 < tg < t:
                t = tg
        return vadd(cp, vmul(d, t))

    def _begin_grab(self, sp, x, y):
        """Hang the spaz from an invisible prop that follows the finger.

        A spaz's hold_node is joined to its torso by a spring about
        HOLD_HEIGHT above it, so dragging the prop drags the spaz along
        by its hands (and it dangles, ragdoll style).
        """
        with self.sv.context:
            n = sp['n']
            c = self._center(sp)
            if c is None or not n.exists():
                return
            start = (c[0], c[1] + self.HOLD_HEIGHT, c[2])
            # The prop must be HEAVY. The hold joint is a soft spring
            # between the torso and the prop, and a soft constraint can
            # only push as hard as the lighter of its two bodies lets
            # it: with a featherweight prop the spring force on the
            # torso is ~zero, so the hands stretch to the prop and
            # nothing else follows. It is collisionless and we place
            # it by hand every tick, so extra mass costs nothing.
            # (density is capped at 100; mass = density * 4/3*pi*(0.3*scale)^3)
            prop = bs.newnode(
                'prop',
                attrs={
                    'body': 'sphere',
                    'body_scale': 1.0,
                    'density': 100.0,
                    'gravity_scale': 0.0,
                    'max_speed': 200.0,
                    'shadow_size': 0.0,
                    'is_area_of_interest': False,
                    'materials': [self.ghost_mat],
                    'position': start,
                },
            )
            try:
                n.hold_node = prop
            except Exception:
                logging.exception('spazbox: hold_node failed')
                prop.delete(ignore_missing=True)
                self.say('Could not grab that one (see log).')
                return
            # The grabbed spot: where the finger's ray meets the camera-
            # facing plane through the spaz's center.
            cp, ct = tuple(self.cp), tuple(self.ct)
            fwd = camera_basis(cp, ct)[0]
            d0 = screen_ray(x, y, cp, ct)
            depth = max(0.5, vdot(vsub(c, cp), fwd))
            f0 = vadd(cp, vmul(d0, depth / max(1e-3, vdot(d0, fwd))))
            off = vsub(c, f0)  # Keeps the grabbed spot under the finger.
            floor_c = c[1]
            if self.rest_y is not None:
                floor_c = min(floor_c, self.rest_y - 0.05)
            self.grab = {
                'sp': sp,
                'prop': prop,
                'anchor': f0,
                'off': off,
                'floor': floor_c,  # Lowest the spaz's center may go.
                'ground': floor_c - off[1],  # Same, for the grabbed spot.
                'pos': start,
            }
            self.say('Grabbed. Let go to drop it.')

    def _grab_step(self, g):
        sp, prop = g['sp'], g['prop']
        if not sp['n'].exists() or not prop.exists():
            self.release()
            return
        fx, fy = self.finger
        p = self._drag_point(fx, fy, g['anchor'], g['ground'])
        want = vadd(p, g['off'])
        want = (
            min(max(want[0], GRAB_LIM[0][0]), GRAB_LIM[0][1]),
            min(max(want[1], g['floor']), GRAB_LIM[1][1]) + self.HOLD_HEIGHT,
            min(max(want[2], GRAB_LIM[2][0]), GRAB_LIM[2][1]),
        )
        pos = g['pos']
        new = vadd(pos, vmul(vsub(want, pos), 0.6))
        # Tell the prop how fast it is going too, so the spring's
        # damping sees a moving anchor rather than a teleporting one.
        vel = vmul(vsub(new, pos), 60.0)
        sp_ = vlen(vel)
        if sp_ > 60.0:
            vel = vmul(vel, 60.0 / sp_)
        g['pos'] = new
        with self.sv.context:
            prop.position = new
            prop.velocity = vel

    def release(self, fling=True):
        """Let go: drop the spaz and remove the prop."""
        g, self.grab = self.grab, None
        if g is None:
            return
        with self.sv.context:
            n, prop = g['sp']['n'], g['prop']
            if n.exists():
                try:
                    n.hold_node = None
                except Exception:
                    logging.exception('spazbox: dropping failed')
            if prop.exists():
                prop.delete(ignore_missing=True)
        if fling:
            self.say('Dropped.')

    # -- Actions ------------------------------------------------------

    @staticmethod
    def _impulse(sp, them, mag, radius, force_dir=(0.0, 1.0, 0.0)):
        sp['n'].handlemessage(
            'impulse',
            them[0], them[1], them[2],
            0.0, 0.0, 0.0,
            mag, 0.0, radius, 0,
            force_dir[0], force_dir[1], force_dir[2],
        )

    def _sound(self, names, pos, volume=1.0):
        try:
            bs.getsound(random.choice(names)).play(volume, position=pos)
        except Exception:
            pass

    def _retire(self, sp, delay):
        """Let a dead spaz lie there a moment, then remove it."""
        sp['dying'] = True

        def gone(n=sp['n']):
            if n.exists():
                n.delete(ignore_missing=True)
            if sp in self.spazzes:
                self.spazzes.remove(sp)

        bs.timer(delay, bs.CallStrict(gone))

    def _die(self, sp, delay=2.0):
        n = sp['n']
        sp['hurt'] = 1.0
        n.hurt = 1.0
        n.dead = True
        try:
            n.handlemessage('hurt_sound')
        except Exception:
            pass
        self._retire(sp, delay)

    def do_action(self, sp, idx):
        name = ACTIONS[idx]
        if name == 'Surprise me':
            idx = random.randrange(len(ACTIONS) - 1)
            name = ACTIONS[idx]
        with self.sv.context:
            n = sp['n']
            if not n.exists():
                return
            c = self._center(sp) or (0.0, 0.0, 0.0)
            try:
                msg = getattr(self, '_act_' + str(idx))(sp, n, c)
            except Exception:
                logging.exception('spazbox: action %s failed', name)
                msg = f'{name} failed (see log).'
        self.say(msg or name)

    def _act_0(self, sp, n, c):  # Damage
        sp['hurt'] = min(1.0, sp['hurt'] + 0.34)
        n.hurt = sp['hurt']
        n.handlemessage('flash')
        n.handlemessage('hurt_sound')
        a = random.uniform(0.0, math.tau)
        them = (c[0] + 0.5 * math.cos(a), c[1], c[2] + 0.5 * math.sin(a))
        self._impulse(sp, them, 750.0, 3.0, (-math.cos(a), 0.4, -math.sin(a)))
        n.handlemessage('knockout', 400.0)
        if sp['hurt'] >= 1.0:
            self._die(sp)
            return 'Damage: that was the last of it.'
        return f'Damage: {int(sp["hurt"] * 100)}% hurt.'

    def _act_1(self, sp, n, c):  # Heal
        sp['hurt'] = 0.0
        n.hurt = 0.0
        n.frozen = False
        n.handlemessage('flash')
        n.handlemessage('celebrate', 1200)
        return 'Healed.'

    def _act_2(self, sp, n, c):  # Freeze
        n.frozen = True
        self._sound(['freeze'], c)

        def thaw(node=n):
            if node.exists():
                node.frozen = False

        bs.timer(4.0, bs.CallStrict(thaw))
        return 'Frozen for 4 seconds.'

    def _act_3(self, sp, n, c):  # Shatter
        self._sound(['shatter', 'splatter'], c)
        n.hurt = 1.0
        n.dead = True
        n.shattered = random.choice((1, 2))
        self._retire(sp, 2.0)
        return 'Shattered.'

    def _boom(self, c, radius=2.0):
        try:
            ex = bs.newnode(
                'explosion',
                attrs={
                    'position': c,
                    'velocity': (0.0, 0.0, 0.0),
                    'radius': radius,
                    'big': False,
                },
            )
            bs.timer(1.0, ex.delete)
        except Exception:
            logging.exception('spazbox: explosion failed')
        try:
            bs.emitfx(
                position=c,
                count=int(4 + random.random() * 4),
                emit_type='tendrils',
                tendril_type='smoke',
            )
            bs.emitfx(position=c, emit_type='distortion', spread=2.0)
            bs.emitfx(
                position=c, count=25, scale=0.8, spread=1.2, chunk_type='spark'
            )
        except Exception:
            logging.exception('spazbox: emitfx failed')
        self._sound(['explosion01', 'explosion02', 'explosion03'], c, 1.5)

    def _act_4(self, sp, n, c):  # Blow up
        self._boom(c)
        blast = (c[0], c[1] - 0.2, c[2])
        for other in self.spazzes:
            if other is sp or other['dying'] or not other['n'].exists():
                continue
            self._impulse(other, blast, 1600.0, 2.5)
            other['n'].handlemessage('knockout', 400.0)
        self._impulse(sp, blast, 1600.0, 2.5)
        self._die(sp, 2.5)
        return 'Boom.'

    def _act_5(self, sp, n, c):  # Kill
        self._die(sp)
        return 'Killed.'

    def _act_6(self, sp, n, c):  # Launch
        them = (
            c[0] + random.uniform(-0.15, 0.15),
            c[1] - 0.4,
            c[2] + random.uniform(-0.15, 0.15),
        )
        self._impulse(sp, them, 1900.0, 3.0)
        n.handlemessage('knockout', 300.0)
        return 'Launched.'

    def _act_7(self, sp, n, c):  # Celebrate
        n.handlemessage('celebrate', 2500)
        n.jump_pressed = True

        def unjump(node=n):
            if node.exists():
                node.jump_pressed = False

        bs.timer(0.15, bs.CallStrict(unjump))
        return 'Celebrating.'

    def _act_8(self, sp, n, c):  # Boxing gloves
        sp['gloves'] = not sp['gloves']
        n.boxing_gloves = sp['gloves']
        n.handlemessage('flash')
        return 'Gloves on.' if sp['gloves'] else 'Gloves off.'

    def _act_9(self, sp, n, c):  # Recolor
        col, hl = random_colors()
        n.color = col
        n.highlight = hl
        n.handlemessage('flash')
        return 'New colors.'


# --------------------------------------------------------------------
# The window.
# --------------------------------------------------------------------


def type_id():
    return DepictionTypeID.CHARACTER_VIEWER.value


_hooked = None


def hook():
    """Make our depiction resolve to our viewer (same trick as flashback)."""
    global _hooked
    ui = bui.app.ui_v1
    tid = type_id()
    cur = ui.live_depictions.get(tid)
    if cur is not None and cur is _hooked:
        return

    def maker(key, js):
        try:
            d = dataclass_from_json(Depiction, js)
            if isinstance(d, CharacterViewerDepiction) and d.spaz == MARK:
                v = ui.viewers.get(key, SpazViewer)
                if v is None:
                    v = SpazViewer()
                    ui.viewers.add(key, v)
                return v
        except Exception:
            logging.exception('spazbox: depiction maker failed')
        return cur(key, js) if cur is not None else None

    maker.spzb = True
    _hooked = maker
    ui.live_depictions[tid] = maker


class SpazWindow:
    cur = None

    def __init__(self):
        hook()
        self.closing = False
        self.vid = f'{KEY}|{type_id()}'
        vw, vh = bui.get_virtual_screen_size()
        zoom = max(0.4, min(1.7, vw * 0.95 / WW, vh * 0.93 / HH))
        parent = bui.get_special_widget('overlay_stack')
        self.root = bui.containerwidget(
            parent=parent,
            size=(WW, HH),
            scale=zoom,
            background=False,
            transition='in_scale',
        )
        # Absorb presses meant for what is behind us.
        bui.buttonwidget(
            parent=self.root,
            texture=bui.gettexture('empty'),
            enable_sound=False,
            label='',
            size=(WW, HH),
            position=(0, 0),
        )
        white = bui.gettexture('white')
        bui.imagewidget(
            parent=self.root, texture=white, size=(WW + 2, HH + 2),
            position=(-1, -1), color=(0.6, 0.6, 0.6),
        )
        bui.imagewidget(
            parent=self.root, texture=white, size=(WW, HH),
            position=(0, 0), color=(0.94, 0.94, 0.94),
        )
        bui.imagewidget(
            parent=self.root, texture=white, size=(WW, TITLE_H),
            position=(0, HH - TITLE_H), color=(0.88, 0.88, 0.88),
        )
        bui.textwidget(
            parent=self.root,
            position=(16, HH - TITLE_H / 2),
            size=(0, 0),
            text='Spazbox',
            h_align='left',
            v_align='center',
            scale=0.9,
            maxwidth=WW - 80,
            color=(0.1, 0.1, 0.1),
        )
        self.xbtn = bui.buttonwidget(
            parent=self.root,
            texture=white,
            color=(0.88, 0.88, 0.88),
            textcolor=(0.1, 0.1, 0.1),
            enable_sound=False,
            size=(TITLE_H * 0.9, TITLE_H * 0.9),
            position=(WW - TITLE_H * 0.95, HH - TITLE_H * 0.95),
            label=bui.SpecialChar.CLOSE.value,
            on_activate_call=self.close,
        )
        bui.containerwidget(edit=self.root, cancel_button=self.xbtn)

        # The scene.
        viewer = SpazViewer()
        bui.app.ui_v1.viewers.add(self.vid, viewer)
        self.viewer = viewer
        bui.imagewidget(
            parent=self.root, texture=white, size=(VW + 2, VH + 2),
            position=(VX - 1, VY - 1), color=(0.5, 0.5, 0.5),
        )
        self.pic = bui.imagewidget(
            parent=self.root,
            position=(VX, VY),
            size=(VW, VH),
            depiction_key=KEY,
            depiction_take_input=True,
            depiction_small_placeholder=True,
            depiction_overlay=True,
            depiction_backing_color=(0.04, 0.04, 0.06, 1.0),
            depiction=dataclass_to_json(CharacterViewerDepiction(spaz=MARK)),
        )

        viewer.attach_ui(self.root)

        # Toolbar.
        ink = (0.15, 0.15, 0.15)
        bui.textwidget(
            parent=self.root,
            position=(16, TBY + TBH / 2),
            size=(0, 0),
            text='Tap does',
            h_align='left',
            v_align='center',
            scale=0.8,
            maxwidth=70,
            color=ink,
        )
        self.act_dd = Dropdown(
            self.root,
            ACTIONS,
            0,
            position=(88, TBY),
            size=(190, TBH),
            on_value_change=self.pick_action,
        )
        self.count_dd = Dropdown(
            self.root,
            [f'{n} spazzes' for n in COUNTS],
            COUNTS.index(8),
            position=(292, TBY),
            size=(150, TBH),
            on_value_change=self.pick_count,
        )
        self.shuffle_btn = Button(
            self.root,
            size=(150, TBH),
            position=(WW - 16 - 150, TBY),
            label='Shuffle',
            color=(0.0, 0.0, 0.0),
            textcolor=(1, 1, 1),
            on_activate_call=self.shuffle,
        )

        # Status line.
        self.status = bui.textwidget(
            parent=self.root,
            position=(VX, 10 + 12),
            size=(0, 0),
            text='Tap a spaz: action. Swipe: look. Hold a spaz, then swipe: grab. Analog: fly.',
            h_align='left',
            v_align='center',
            scale=0.7,
            maxwidth=VW,
            color=ink,
        )
        viewer.on_status = self.say
        SpazWindow.cur = self

    def say(self, text):
        if self.root.exists() and self.status.exists():
            bui.textwidget(edit=self.status, text=text)

    def pick_action(self, idx, _name):
        self.viewer.action = idx
        self.say(f'Tap action: {ACTIONS[idx]}.')

    def pick_count(self, idx, _name):
        self.viewer.set_count(COUNTS[idx])

    def shuffle(self):
        bui.getsound('deek').play()
        self.viewer.shuffle()

    def close(self):
        if self.closing:
            return
        self.closing = True
        bui.getsound('swish').play()
        self.viewer.on_status = None
        try:
            bui.app.ui_v1.viewers.remove(self.vid)
        except Exception:
            logging.exception('spazbox: removing viewer failed')
        if self.root.exists():
            bui.containerwidget(edit=self.root, transition='out_scale')
        if SpazWindow.cur is self:
            SpazWindow.cur = None


def open_window(*_):
    try:
        cur = SpazWindow.cur
        if cur is not None and cur.root.exists() and not cur.closing:
            return
        SpazWindow()
    except Exception:
        logging.exception('spazbox: could not open window')
        bui.screenmessage('Spazbox failed (see log)', color=(1, 0.3, 0.3))


def patch():
    """Add a Spazbox entry to the in-game menu so you can reopen it."""
    try:
        from bauiv1lib.ingamemenu import InGameMenuWindow
    except Exception:
        return
    cls = InGameMenuWindow
    orig = cls._get_custom_menu_entries
    if getattr(orig, 'spzb', False):
        return

    def entries(self):
        r = list(orig(self))
        r.append({'label': 'Spazbox', 'call': open_window})
        return r

    entries.spzb = True
    cls._get_custom_menu_entries = entries


# ba_meta export babase.Plugin
class byBordd(babase.Plugin):
    def on_app_running(self):
        patch()
        # Give the main menu a moment to come up first.
        babase.apptimer(2.0, open_window)
