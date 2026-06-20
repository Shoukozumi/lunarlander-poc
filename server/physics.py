"""
Analytic Lunar Lander physics — authoritative, server-side, Gym-ready.

Deliberately hand-written (NOT Box2D) so the exact closed-form dynamics can be
transcribed verbatim wherever parity is ever needed, and — more importantly —
so this same class becomes the RL *training environment* verbatim when the L2C
coaching policy is added after Wei approves the proposal.

Coordinate convention: world `y` increases UPWARD; ground sits near y=0 and the
lander spawns near the top. The browser client flips y for canvas rendering.

Control model (rotation intentionally dropped — single 2-axis joystick):
    action = (ax, ay)
        ax in [-1, 1]  lateral thrust   (left / right)
        ay in [ 0, 1]  main thrust      (up only)

Difficulty model (see DESIGN.md "Difficulty model"): tight landing tolerances,
small + randomized pads, reduced thrust authority, a tight fuel budget, and an
OBSERVABLE wind field (per-episode constant + gentle gust). Every disturbance is
exposed in `observation()` so the future expert policy can still solve it; wind
is bounded under lateral authority so it is always counterable.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Optional


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


@dataclass
class LanderParams:
    """All tunables in one place. These same numbers train the future expert."""
    width: float = 1000.0
    height: float = 700.0
    gravity: float = 32.0          # downward accel (units/s^2)
    main_accel: float = 64.0       # upward accel at ay = 1.0  (hover ratio g/main = 0.50)
    side_accel: float = 26.0       # lateral accel at |ax| = 1.0
    fuel_burn_main: float = 0.085  # fuel/sec at ay = 1.0
    fuel_burn_side: float = 0.050  # fuel/sec at |ax| = 1.0
    start_fuel: float = 0.65       # tight budget (~1.6x expert-optimal, harness-tuned)
    land_vx_max: float = 12.0      # soft-land horizontal speed ceiling
    land_vy_max: float = 18.0      # soft-land vertical speed ceiling
    lander_radius: float = 13.0    # collision radius (center -> bottom)
    lander_half_width: float = 16.0  # footprint half-width for pad-fit check
    start_y_frac: float = 0.9      # spawn height as fraction of world height
    dt: float = 1.0 / 60.0         # fixed simulation timestep (60 Hz)
    wind_authority_frac: float = 0.45  # |wind| <= this * side_accel, always counterable


@dataclass
class PadSpec:
    """A landing pad and how much it is randomized per attempt."""
    center: float          # base center as fraction of world width
    width: float           # base pad width (px)
    y: float               # pad surface height (world y)
    center_jitter: float = 0.0   # +/- fraction of W applied to center per episode
    width_jitter: float = 0.0    # +/- px applied to width per episode


@dataclass
class WindProfile:
    """Per-episode horizontal wind: a constant plus a smooth gust.

    base_max  -> the constant is drawn from U(-base_max, base_max)
    gust_amp  -> amplitude of a sinusoidal gust (units/s^2)
    period_*  -> the gust period (seconds) is drawn from U(period_min, period_max)
    The effective wind is clamped to +/- (wind_authority_frac * side_accel).
    """
    base_max: float = 0.0
    gust_amp: float = 0.0
    period_min: float = 3.0
    period_max: float = 7.0


@dataclass
class CourseProfile:
    """One course: its pads and its wind, forming a difficulty gradient."""
    pads: list
    wind: WindProfile = field(default_factory=WindProfile)
    pinnacle: bool = False   # raise the pad(s) on a lowered surround (a platform)


# Courses ordered by difficulty. Pads are small (footprint is 32 px) and their
# centers/widths are randomized each attempt; wind grows across courses. Keep a
# clear vertical corridor above each pad so a target-aware policy always solves it.
_COURSES = {
    "classic": CourseProfile(
        pads=[PadSpec(0.50, 64.0, 150.0, center_jitter=0.18, width_jitter=8.0)],
        wind=WindProfile(base_max=3.0, gust_amp=1.5),
    ),
    "twin": CourseProfile(
        pads=[PadSpec(0.28, 56.0, 135.0, center_jitter=0.06, width_jitter=6.0),
              PadSpec(0.74, 56.0, 185.0, center_jitter=0.06, width_jitter=6.0)],
        wind=WindProfile(base_max=5.0, gust_amp=2.0),
    ),
    "ridge": CourseProfile(
        pads=[PadSpec(0.70, 64.0, 205.0, center_jitter=0.05, width_jitter=4.0)],
        wind=WindProfile(base_max=6.0, gust_amp=2.0),
        pinnacle=True,
    ),
}


class LunarLanderEnv:
    """Stateful, Gym-faithful analytic lander.

    Live game loop and (future) RL training share this exact object:
        reset() -> obs
        step(action) -> (obs, reward, terminated, truncated, info)
    """

    metadata = {"action_dim": 2, "obs_dim": 9, "axes": ("ax_lateral", "ay_main")}

    def __init__(self, params: Optional[LanderParams] = None,
                 terrain_id: str = "classic"):
        self.p = params or LanderParams()
        self.dt = self.p.dt
        self.terrain_id = terrain_id if terrain_id in _COURSES else "classic"
        self._rng = random.Random()
        self.terrain: list[tuple[float, float]] = []
        self.pads: list[dict] = []
        self.state: dict = {}
        self.tick: int = 0
        # per-episode wind parameters (set in reset)
        self._w0: float = 0.0
        self._w_gust: float = 0.0
        self._w_period: float = 5.0
        self._w_phase: float = 0.0
        self._w_max: float = 0.0
        self.reset()

    # ------------------------------------------------------------------ build
    def _build_terrain(self, terrain_id: str) -> None:
        rng = self._rng
        W, H = self.p.width, self.p.height
        course = _COURSES[terrain_id]
        base = H * 0.20
        nonpad_base = base * (0.5 if course.pinnacle else 1.0)

        pads_px = []
        for spec in course.pads:
            cf = _clamp(spec.center + rng.uniform(-1, 1) * spec.center_jitter, 0.12, 0.88)
            w = max(40.0, spec.width + rng.uniform(-1, 1) * spec.width_jitter)
            cx = _clamp(cf * W, w / 2.0 + 20.0, W - w / 2.0 - 20.0)
            pads_px.append([cx - w / 2.0, cx + w / 2.0, spec.y])
        pads_px.sort()

        verts: list[tuple[float, float]] = [
            (0.0, max(45.0, nonpad_base + rng.uniform(-1, 1) * H * 0.05))]
        pad_meta: list[dict] = []
        step = W / 22.0
        cur = step
        pad_i = 0
        while cur < W:
            if pad_i < len(pads_px) and cur >= pads_px[pad_i][0]:
                xl, xr, py = pads_px[pad_i]
                verts.append((xl, py))   # flat pad segment
                verts.append((xr, py))
                pad_meta.append({"x_left": xl, "x_right": xr, "y": py,
                                 "idx": pad_i})
                cur = xr + step
                pad_i += 1
                continue
            yy = base + rng.uniform(-1, 1) * H * 0.11 if not course.pinnacle else \
                nonpad_base + rng.uniform(-1, 1) * H * 0.06
            yy = _clamp(yy, 45.0, H * 0.5)
            verts.append((cur, yy))
            cur += step
        verts.append((W, max(45.0, nonpad_base + rng.uniform(-1, 1) * H * 0.05)))

        self.terrain = verts
        self.pads = pad_meta

    def _ground_y(self, x: float) -> float:
        v = self.terrain
        if x <= v[0][0]:
            return v[0][1]
        if x >= v[-1][0]:
            return v[-1][1]
        for i in range(len(v) - 1):
            x0, y0 = v[i]
            x1, y1 = v[i + 1]
            if x0 <= x <= x1:
                if x1 == x0:
                    return max(y0, y1)
                t = (x - x0) / (x1 - x0)
                return y0 + t * (y1 - y0)
        return v[-1][1]

    def _pad_at(self, x: float) -> Optional[dict]:
        for pad in self.pads:
            if pad["x_left"] <= x <= pad["x_right"]:
                return pad
        return None

    def _target_pad(self) -> Optional[dict]:
        """The goal pad the observation points at: the nearest by horizontal x."""
        if not self.pads:
            return None
        x = self.state.get("x", 0.0)
        return min(self.pads,
                   key=lambda pd: abs(0.5 * (pd["x_left"] + pd["x_right"]) - x))

    # ------------------------------------------------------------------ wind
    def _wind_at(self, tick: int) -> float:
        t = tick * self.dt
        w = self._w0 + self._w_gust * math.sin(
            2.0 * math.pi * t / self._w_period + self._w_phase)
        return _clamp(w, -self._w_max, self._w_max)

    # ------------------------------------------------------------------ gym api
    def reset(self, *, seed: Optional[int] = None,
              terrain_id: Optional[str] = None) -> list:
        if terrain_id is not None and terrain_id in _COURSES:
            self.terrain_id = terrain_id
        if seed is not None:
            self._rng.seed(seed)
        course = _COURSES[self.terrain_id]
        self._build_terrain(self.terrain_id)

        # per-episode wind: constant + gust, bounded under lateral authority
        wp = course.wind
        self._w_max = self.p.wind_authority_frac * self.p.side_accel
        self._w0 = self._rng.uniform(-wp.base_max, wp.base_max)
        self._w_gust = wp.gust_amp
        self._w_period = self._rng.uniform(wp.period_min, wp.period_max)
        self._w_phase = self._rng.uniform(0.0, 2.0 * math.pi)

        W, H = self.p.width, self.p.height
        self.state = {
            "x": W * 0.5 + self._rng.uniform(-1, 1) * W * 0.18,
            "y": H * self.p.start_y_frac,
            "vx": self._rng.uniform(-25.0, 25.0),
            "vy": self._rng.uniform(-12.0, 0.0),
            "fuel": self.p.start_fuel,
            "status": "flying",   # flying | landed | crashed
            "wind": round(self._wind_at(0), 3),
        }
        self.tick = 0
        return self.observation()

    def step(self, action) -> tuple:
        s = self.state
        if s["status"] != "flying":
            return self.observation(), 0.0, True, False, self._info()

        ax = _clamp(float(action[0]), -1.0, 1.0)
        ay = _clamp(float(action[1]), 0.0, 1.0)
        if s["fuel"] <= 0.0:        # out of fuel -> no thrust authority
            ax = ay = 0.0

        p, dt = self.p, self.dt
        wind = self._wind_at(self.tick)
        s["wind"] = round(wind, 3)
        acc_x = ax * p.side_accel + wind
        acc_y = ay * p.main_accel - p.gravity

        # semi-implicit (symplectic) Euler: update velocity, then position
        s["vx"] += acc_x * dt
        s["vy"] += acc_y * dt
        s["x"] += s["vx"] * dt
        s["y"] += s["vy"] * dt

        burn = (ay * p.fuel_burn_main + abs(ax) * p.fuel_burn_side) * dt
        s["fuel"] = max(0.0, s["fuel"] - burn)

        # side walls + ceiling
        if s["x"] < 0.0:
            s["x"], s["vx"] = 0.0, 0.0
        elif s["x"] > p.width:
            s["x"], s["vx"] = p.width, 0.0
        if s["y"] > p.height:
            s["y"], s["vy"] = p.height, min(s["vy"], 0.0)

        self.tick += 1

        # ground contact
        ground = self._ground_y(s["x"])
        if s["y"] - p.lander_radius <= ground:
            s["y"] = ground + p.lander_radius
            pad = self._pad_at(s["x"])
            fits = (pad is not None
                    and (s["x"] - p.lander_half_width) >= pad["x_left"]
                    and (s["x"] + p.lander_half_width) <= pad["x_right"])
            slow = abs(s["vx"]) <= p.land_vx_max and abs(s["vy"]) <= p.land_vy_max
            s["status"] = "landed" if (fits and slow) else "crashed"
            s["impact_vx"] = round(s["vx"], 1)
            s["impact_vy"] = round(s["vy"], 1)
            s["vx"] = s["vy"] = 0.0

        terminated = s["status"] != "flying"
        return self.observation(), self.reward(), terminated, False, self._info()

    # ------------------------------------------------------------------ outputs
    def observation(self) -> list:
        """Normalized, goal-and-wind-aware observation — the future policy's input.

        9-vector: lander state (5) + target-pad geometry (3) + wind (1). The pad
        and wind terms are what make randomized pads and wind solvable for the
        expert; without them the goal and the disturbance are unobservable.
        """
        s, p = self.state, self.p
        tp = self._target_pad()
        if tp is not None:
            pad_cx = 0.5 * (tp["x_left"] + tp["x_right"])
            pad_hw = 0.5 * (tp["x_right"] - tp["x_left"])
            pad_y = tp["y"]
        else:
            pad_cx, pad_hw, pad_y = s["x"], 0.0, 0.0
        return [
            (s["x"] / p.width) * 2.0 - 1.0,
            (s["y"] / p.height) * 2.0 - 1.0,
            s["vx"] / 100.0,
            s["vy"] / 100.0,
            s["fuel"],
            (pad_cx - s["x"]) / p.width,    # signed horizontal distance to pad
            (pad_y - s["y"]) / p.height,    # height above the pad
            pad_hw / p.width,               # how tight the target is
            s.get("wind", 0.0) / p.side_accel,  # wind as a fraction of lateral authority
        ]

    def reward(self) -> float:
        """Placeholder shaping so the env is RL-ready; the real coaching-aware
        reward is defined post-approval alongside the L2C policy."""
        s = self.state
        if s["status"] == "landed":
            return 100.0
        if s["status"] == "crashed":
            return -100.0
        return 0.0

    def _info(self) -> dict:
        return {"tick": self.tick, "terrain_id": self.terrain_id,
                "wind": self.state.get("wind", 0.0)}
