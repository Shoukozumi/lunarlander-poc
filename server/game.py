"""
GameSession — one live lander game per WebSocket connection.

This module owns the server tick and, critically, the **reserved coaching
seam**: the exact place where the L2C control-scaffolding policy plugs in after
Wei approves the proposal. In this PoC the seam is wired and visible but inert.
"""

from __future__ import annotations

from physics import LunarLanderEnv


class CoachSeam:
    """RESERVED integration point for the L2C control-scaffolding policy.

    After approval this loads an RL expert policy and a blend schedule:
        a_E   = policy(state)
        alpha = blend_schedule(state, progress, learner_model)
    and the tick blends  a_act = (1 - alpha) * a_H + alpha * a_E.

    In the PoC it is a pass-through no-op: alpha = 0, so a_act == a_H exactly,
    and it emits no coaching cues. The shape of `advise()` is the contract the
    real policy must satisfy, so dropping the policy in later changes nothing
    else in the tick.
    """

    enabled = False

    def advise(self, state: dict, a_H: tuple[float, float]):
        a_E = (0.0, 0.0)   # expert action  (policy(state) later)
        alpha = 0.0        # blend weight    (schedule(...) later)
        cues: list[str] = []   # on-surface coaching cues (arrows, ghost, etc.)
        text = ""              # coaching panel text
        return a_E, alpha, cues, text


class GameSession:
    def __init__(self, terrain_id: str = "classic"):
        self.env = LunarLanderEnv(terrain_id=terrain_id)
        self.coach = CoachSeam()
        self.last_input = {"ax": 0.0, "ay": 0.0, "seq": 0}
        self.last_coach = {"text": "", "alpha": 0.0, "cues": []}
        self.attempts = {"landed": 0, "crashed": 0}
        self._counted = False

    # ----------------------------------------------------------------- inputs
    def set_input(self, ax: float, ay: float, seq: int) -> None:
        # ignore out-of-order packets (FPS-style seq guard)
        if seq < self.last_input["seq"]:
            return
        self.last_input = {"ax": ax, "ay": ay, "seq": seq}

    def reset(self, terrain_id: str | None = None) -> None:
        self.env.reset(terrain_id=terrain_id)
        self.last_input = {"ax": 0.0, "ay": 0.0, "seq": 0}
        self.last_coach = {"text": "", "alpha": 0.0, "cues": []}
        self._counted = False

    # ------------------------------------------------------------------- tick
    def tick(self) -> None:
        a_H = (self.last_input["ax"], self.last_input["ay"])

        # ============================ RESERVED COACHING SEAM ============================
        a_E, alpha, cues, text = self.coach.advise(self.env.state, a_H)
        a_act = (
            (1.0 - alpha) * a_H[0] + alpha * a_E[0],
            (1.0 - alpha) * a_H[1] + alpha * a_E[1],
        )
        # In the PoC alpha == 0, so a_act == a_H exactly. This is the only line
        # that changes when the real L2C policy is dropped in.
        # ===============================================================================

        self.last_coach = {"text": text, "alpha": alpha, "cues": cues}
        self.env.step(a_act)

        status = self.env.state["status"]
        if status in ("landed", "crashed") and not self._counted:
            self.attempts[status] += 1
            self._counted = True
