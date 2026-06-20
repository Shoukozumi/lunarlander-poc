"""
JSON message protocol (PoC).

client -> server
    {"type": "input", "ax": -1..1, "ay": 0..1, "seq": int, "t": ms}
    {"type": "reset", "terrain_id": "classic"|"twin"|"ridge"|null}

server -> client
    {"type": "init",  ...}    once per attempt: world dims, terrain, pads, params
    {"type": "state", ...}    every 60 Hz tick: lander state + wind + attempt tally
    {"type": "coach", ...}    RESERVED, inert in the PoC (empty cues/text)

Plain JSON is chosen for debuggability; a binary/MessagePack upgrade is only
warranted if profiling ever demands it.
"""

from __future__ import annotations

from game import GameSession


def init_message(session: GameSession) -> dict:
    env = session.env
    p = env.p
    return {
        "type": "init",
        "world": {"width": p.width, "height": p.height},
        "terrain": [[round(x, 2), round(y, 2)] for (x, y) in env.terrain],
        "pads": env.pads,
        "params": {
            "lander_radius": p.lander_radius,
            "lander_half_width": p.lander_half_width,
            "land_vx_max": p.land_vx_max,
            "land_vy_max": p.land_vy_max,
            "start_fuel": p.start_fuel,
            "wind_max": round(p.wind_authority_frac * p.side_accel, 2),
        },
        "terrain_id": env.terrain_id,
    }


def state_message(session: GameSession) -> dict:
    s = session.env.state
    return {
        "type": "state",
        "tick": session.env.tick,
        "x": round(s["x"], 2),
        "y": round(s["y"], 2),
        "vx": round(s["vx"], 2),
        "vy": round(s["vy"], 2),
        "fuel": round(s["fuel"], 4),
        "wind": round(s.get("wind", 0.0), 2),
        "status": s["status"],
        # thrust echo lets the client draw the flame from authoritative input
        "thrust": {"ax": round(session.last_input["ax"], 3),
                   "ay": round(session.last_input["ay"], 3)},
        "impact": {"vx": s.get("impact_vx"), "vy": s.get("impact_vy")},
        "attempts": session.attempts,
    }


def coach_message(session: GameSession) -> dict:
    """RESERVED channel. Inert in the PoC (alpha=0, no text, no cues)."""
    c = session.last_coach
    return {
        "type": "coach",
        "text": c["text"],
        "alpha": c["alpha"],
        "cues": c["cues"],
    }


def parse_client_message(msg: dict, session: GameSession) -> str | None:
    """Apply an inbound client message to the session. Returns an event tag
    ('reset') when the caller must react (e.g. re-send init), else None."""
    mtype = msg.get("type")
    if mtype == "input":
        session.set_input(
            ax=float(msg.get("ax", 0.0)),
            ay=float(msg.get("ay", 0.0)),
            seq=int(msg.get("seq", 0)),
        )
        return None
    if mtype == "reset":
        session.reset(terrain_id=msg.get("terrain_id"))
        return "reset"
    return None
