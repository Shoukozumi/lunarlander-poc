"""Winnability gate for the redesigned PoC difficulty.

Proves the design constraint: an expert-class controller (acting ONLY on the
9-vector observation) lands reliably, while naive novice strategies fail. Run:

    PYTHONPATH=poc/server poc/server/.venv/bin/python harness.py

The expert is alignment-gated: it holds altitude above the target pad until it
is horizontally lined up, then commits a fuel-efficient suicide burn. This is
the key to the pinnacle "ridge" course, where descending before alignment drops
the lander into the valley around the raised platform.
"""
import sys
from dataclasses import replace
from physics import LanderParams, LunarLanderEnv


def expert(obs, p):
    """Target-and-wind-aware controller using ONLY the observation vector."""
    vx = obs[2] * 100.0
    vy = obs[3] * 100.0
    dx = obs[5] * p.width          # pad_cx - x   (>0 pad is right)
    dy = obs[6] * p.height         # pad_y - y    (<0 pad below)
    wind = obs[8] * p.side_accel
    h = max(0.0, -dy) - p.lander_radius   # feet height above the pad surface

    # horizontal: approach-velocity PD with wind feedforward
    desired_vx = max(-55.0, min(55.0, 0.5 * dx))
    ax = max(-1.0, min(1.0, (2.6 * (desired_vx - vx) - wind) / p.side_accel))

    a_max = p.main_accel - p.gravity
    v_touch = 8.0
    # glide-slope floor: stay at least k*|dx| above the pad so we only reach pad
    # height as we close in horizontally. On flat courses dx->0 fast, so the
    # floor vanishes; on the pinnacle it keeps us above the valley until aligned.
    h_min = 0.45 * abs(dx)
    if h < h_min:
        # below the slope: arrest descent / climb back onto it
        desired_vy = max(-30.0, min(20.0, 0.8 * (h_min - h)))
        desired_acc_y = 2.0 * (desired_vy - vy)
        ay = max(0.0, min(1.0, (desired_acc_y + p.gravity) / p.main_accel))
    else:
        # suicide burn: free-fall, then brake on the exact decel envelope
        a_req = (vy * vy - v_touch * v_touch) / (2.0 * max(h, 2.0)) if vy < 0 else 0.0
        ay = max(0.0, min(1.0, (a_req + p.gravity) / p.main_accel)) \
            if a_req >= 0.55 * a_max else 0.0
    return (ax, ay)


def naive(obs, p):
    """Novice 'hover and drop': gentle descent, no targeting, no wind comp."""
    return (0.0, 0.45)


def naive_brake(obs, p):
    """Novice 'late brake': free-fall, slam thrust near the ground."""
    dy = obs[6] * p.height
    height_above = max(0.0, -dy)
    return (0.0, 1.0 if height_above < 110 else 0.0)


def run(controller, course, seeds, params):
    env = LunarLanderEnv(params=params, terrain_id=course)
    landed = 0
    fuel_left = []
    for sd in range(seeds):
        obs = env.reset(seed=sd, terrain_id=course)
        for _ in range(3000):
            obs, _, term, _, _ = env.step(controller(obs, params))
            if term:
                break
        if env.state["status"] == "landed":
            landed += 1
            fuel_left.append(env.state["fuel"])
    rate = landed / seeds
    avg_fuel = sum(fuel_left) / len(fuel_left) if fuel_left else 0.0
    return rate, avg_fuel


def main():
    seeds = 200
    courses = ["classic", "twin", "ridge"]
    p = LanderParams()
    print(f"seeds/course = {seeds}")
    print(f"params: main={p.main_accel} side={p.side_accel} "
          f"fuel={p.start_fuel} tol(vx/vy)={p.land_vx_max}/{p.land_vy_max}\n")
    print(f"{'course':8} {'expert':>8} {'fuelLeft':>9} {'naive':>8} {'lateBrake':>10}")
    ok = True
    for c in courses:
        e_rate, e_fuel = run(expert, c, seeds, p)
        n_rate, _ = run(naive, c, seeds, p)
        b_rate, _ = run(naive_brake, c, seeds, p)
        print(f"{c:8} {e_rate:8.1%} {e_fuel:9.3f} {n_rate:8.1%} {b_rate:10.1%}")
        if e_rate < 0.90:
            ok = False
        if max(n_rate, b_rate) > 0.25:
            ok = False
    print("\nGATE:", "PASS" if ok else "FAIL",
          "(need expert >= 90% AND naive <= 25% on every course)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
