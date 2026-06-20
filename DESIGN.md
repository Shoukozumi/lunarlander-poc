---
type: design-doc
title: "Lunar Lander PoC — Design & Implementation Map"
description: "How the poc/ game works end-to-end: architecture, the load-bearing contracts a code change must not break, a file-by-file map with line anchors, the reserved coaching seam, and extension recipes. Read this before editing the PoC."
status: reviewed
tags: [poc, game, architecture, lunar-lander, design, l2c]
related: ["[[learning-to-coach]]", "[[blending-policy]]", "[[continuous-control]]", "[[game-selection-report]]", "[[game-requirements]]"]
updated: 2026-06-19
---

# Lunar Lander PoC — Design & Implementation Map

> [!abstract] What this is, in one paragraph
> One Python physics engine runs Lunar Lander on the server at 60 Hz. The browser renders state and forwards joystick input; it never simulates physics. The server owns the simulation because the future [[learning-to-coach|L2C]] coaching policy runs server-side and must read state and inject scaffolded controls every tick. The same engine class (`server/physics.py`) becomes the RL training environment later, so the live game and training share identical dynamics by construction. This is a **proof of concept**: no expert and no coaching run yet, but the server seam and the client overlay where they plug in are wired and inert.

> [!tip] How to read this doc (for the next session)
> Read **Orientation** and **Load-bearing contracts** before you touch code. The contracts are the facts a change can silently break. Jump to **Extension recipes** for the common tasks (add a course, drop in the expert, add a message). Use the **File map** for line anchors. To confirm nothing broke, run the commands in **Verification**.

---

## Orientation — the mental model in four facts

1. **The server is authoritative.** `physics.py` is the single source of truth for position, velocity, fuel, and outcome. The client draws what arrives and sends what the player presses. Nothing else.
2. **One engine, two lives.** `LunarLanderEnv` runs the live game now through a Gym-style `reset()` / `step()` API. The same object becomes the RL training env after approval, so a fix to the dynamics fixes both at once.
3. **One control surface.** A single 2-axis joystick. `ax` is lateral thrust in `[-1, 1]`; `ay` is main thrust in `[0, 1]`. Rotation is dropped on purpose, because the [[blending-policy|action blend]] needs an averageable action vector.
4. **The coach is reserved, not built.** The blend line `a_act = (1-α)·a_H + α·a_E` exists and runs every tick with `α = 0`, so today `a_act == a_H`. Dropping in the real policy changes that one call site and nothing else.

---

## Architecture

```mermaid
graph LR
    subgraph Client[Browser - thin renderer]
      J[Joystick / keyboard] --> IN[input loop 60Hz]
      NET[net.js buffer] --> RND[render.js canvas]
      NET --> HUD[hud.js telemetry]
      COV[coach overlay RESERVED] --> RND
    end
    subgraph Server[Python - FastAPI + uvicorn]
      WS[/ws endpoint] --> LOOP[game_loop 60Hz]
      RDR[reader coroutine] --> SESS[GameSession]
      LOOP --> SESS
      SESS --> PHYS[physics.py authoritative]
      SEAM[CoachSeam RESERVED] -.-> SESS
    end
    IN -->|input / reset msgs| WS
    WS --> RDR
    LOOP -->|state msgs| NET
    LOOP -.->|coach msgs RESERVED| COV
```

Each WebSocket connection gets its own `GameSession`. Two coroutines run per connection: `reader()` drains inbound input and reset messages; `game_loop()` advances the simulation at a fixed 60 Hz and broadcasts state. They share the session through the seq-guarded `set_input`.

### The server tick

```mermaid
sequenceDiagram
    participant C as Client
    participant R as reader()
    participant G as GameSession.tick
    participant K as CoachSeam (RESERVED)
    participant P as physics.step
    participant L as game_loop()
    C->>R: input {ax, ay, seq}
    R->>G: set_input (seq guard)
    L->>G: tick() at 60Hz
    G->>K: advise(state, a_H)
    K-->>G: a_E, alpha=0, cues=[], text=""
    G->>G: a_act = (1-alpha)*a_H + alpha*a_E
    G->>P: step(a_act)
    P-->>G: new state, terminated?
    L->>C: state {x,y,vx,vy,fuel,status,attempts}
    L->>C: coach {text,alpha,cues} (inert)
```

One tick of `GameSession.tick` (`game.py:61`):

1. Read the latest input `a_H = (ax, ay)`.
2. **Reserved seam** (`game.py:64`): ask the coach for `a_E`, `alpha`, `cues`, `text`, then blend. With `alpha = 0` the result equals `a_H`.
3. `env.step(a_act)` integrates physics, burns fuel, clamps walls and ceiling, and resolves ground contact.
4. On the first terminal tick, increment the `landed` or `crashed` tally once.
5. `game_loop` broadcasts a `state` message and a (currently inert) `coach` message.

---

## Load-bearing contracts (do not break these)

These four hold the system together. A change that violates one will look fine and fail in a way that is hard to trace.

### 1. Action space

`action = (ax, ay)` with `ax ∈ [-1, 1]` (lateral) and `ay ∈ [0, 1]` (main thrust, up only). `physics.step` clamps both. The future expert must output this same 2-vector. The joystick maps an upward push to `ay` and horizontal to `ax` (`joystick.js`, `read()`).

### 2. Coordinate convention

World `y` increases **upward**. The ground sits near `y = 0` and the lander spawns near the top at `y = 0.9 · height = 630`. Falling means `vy < 0`; main thrust raises `y`. The canvas draws with `y` increasing downward, so `render.js` flips at draw time only, in `_cy(y) = H - y`. State stays in world coordinates everywhere else. Mixing these up is the most likely rendering bug.

### 3. The wire protocol

JSON over one WebSocket. Builders live in `protocol.py`; the client switch lives in `net.js` (`onmessage`).

**Client to server**

| Message | Fields | Effect |
|---|---|---|
| `input` | `ax`, `ay`, `seq`, `t` | Sets the action used on the next tick. Out-of-order `seq` is dropped. |
| `reset` | `terrain_id` (or null) | Rebuilds the env and re-sends `init`. |

**Server to client**

| Message | Fields | When |
|---|---|---|
| `init` | `world{width,height}`, `terrain[[x,y]]`, `pads[{x_left,x_right,y,idx}]`, `params{lander_radius,lander_half_width,land_vx_max,land_vy_max,start_fuel,wind_max}`, `terrain_id` | Once per attempt. Terrain and pads are randomized per attempt and sent here, not per tick. |
| `state` | `tick`, `x`, `y`, `vx`, `vy`, `fuel`, `wind`, `status`, `thrust{ax,ay}`, `impact{vx,vy}`, `attempts{landed,crashed}` | Every tick. `wind` is the current horizontal disturbance (units/s²). |
| `coach` | `text`, `alpha`, `cues` | Every tick. Inert in the PoC. |

Terrain travels once in `init` because it stays fixed for the whole attempt. Adding a per-tick field means editing `state_message` (`protocol.py:41`) and the reader in `hud.js` or `render.js`.

### 4. The fixed timestep

`dt = 1/60` is part of the physics, not a rendering detail. `game_loop` paces itself to wall-clock time and resyncs if it falls behind, but it always advances the sim by one `dt` per tick. RL training will reuse the same `dt`. Do not couple physics to the client frame rate.

---

## File map

Server (`poc/server/`):

| File | Role | Key symbols (anchors) | Touch when |
|---|---|---|---|
| `physics.py` | Authoritative analytic lander; future RL env | `LanderParams` (`:37`), `PadSpec`/`WindProfile`/`CourseProfile` (`:57`/`:67`/`:82`), `_COURSES` (`:92`), `LunarLanderEnv` (`:110`), `_build_terrain` (`:139`), `_wind_at` (`:211`), `step` (`:248`), `observation` (`:301`), `reward` (`:328`) | Changing dynamics, tuning difficulty, adding courses, defining the RL reward |
| `game.py` | Per-connection session + the coaching seam | `CoachSeam` (`:14`), `advise` (`:30`), `GameSession` (`:38`), `tick` (`:61`) | Adding the expert/coach, changing how input maps to the tick |
| `protocol.py` | JSON message builders + inbound parser | `init_message` (`:22`), `state_message` (`:41`), `coach_message` (`:60`), `parse_client_message` (`:71`) | Adding or changing any wire field |
| `app.py` | FastAPI: static mount, `/ws`, the 60 Hz loop | `ws_endpoint` (`:39`), `reader` (`:46`), `game_loop` (`:57`), static mount (`:87`) | Connection lifecycle, tick rate, serving |

Client (`poc/client/`):

| File | Role | Notes |
|---|---|---|
| `index.html` | Layout: canvas, HUD, course buttons, joystick, reserved coach overlay | The `#coach-overlay` block is the reserved UI region |
| `styles.css` | Dark theme; touch joystick shows on coarse pointers | `@media (pointer: coarse)` reveals the joystick |
| `src/net.js` | WebSocket transport; monotonic `seq`; `prev`/`latest` snapshot buffer; auto-reconnect | The snapshot buffer feeds interpolation |
| `src/joystick.js` | Pointer + keyboard input; resolves to `(ax, ay)` | Up push and `↑`/Space map to `ay` |
| `src/render.js` | Canvas drawing: stars, terrain, pads, lander, flames | Owns the `y` flip in `_cy` |
| `src/hud.js` | Telemetry, fuel gauge, tally, banner, coach panel | `updateCoach` is the reserved client hook |
| `src/main.js` | Wiring; 60 Hz input `setInterval`; rAF render loop with `interp()` | Entry point loaded by `index.html` |

---

## The reserved coaching seam (the reason the PoC exists)

The whole point of the server-authoritative design is that the [[learning-to-coach|L2C]] policy can sit inside the tick. Two reserved spots make that a drop-in:

**Server.** `CoachSeam.advise` lives in `game.py:30`. Today it returns a zero expert action, `alpha = 0`, no cues, and empty text. The tick blends with the standard convex form:

$$a_{act} = (1-\alpha)\,a_H + \alpha\,a_E$$

When the policy lands, `advise` returns `a_E = policy(observation)` and `alpha = schedule(...)`, and sets `enabled = True`. The blend call site at `game.py:66` does not change. The policy reads `LunarLanderEnv.observation()` (a 9-vector: normalized lander state `x`, `y`, `vx`, `vy`, `fuel`; target-pad geometry `pad_dx`, `pad_dy`, `pad_half_width`; and `wind`) and outputs the 2-action `(ax, ay)`. The pad and wind terms are load-bearing: they are what make the randomized pads and wind *solvable* for the expert. Any disturbance the policy must counter has to be observable, or the course is unfair to the expert too.

**Client.** The `#coach-overlay` panel in `index.html` is driven by `hud.updateCoach`. It already renders the `alpha` bar from the `coach` message. Coaching text and on-surface cues render here once `advise` emits them.

> [!note] Why this matters for the role
> This seam is the concrete artifact behind the [[blending-policy]] in the proposal to Wei. It shows the integration point exists and is small, which de-risks the "RL policy plugs into a live game" claim.

---

## Physics model

State: `x, y, vx, vy, fuel, status` where `status ∈ {flying, landed, crashed}`.

Per step, with action `(ax, ay)` clamped to the action space and `dt = 1/60`:

$$
\begin{aligned}
a_x &= ax \cdot \text{side\_accel} + \text{wind}(t) \\
a_y &= ay \cdot \text{main\_accel} - g \\
v_x &\mathrel{+}= a_x\,dt, \quad v_y \mathrel{+}= a_y\,dt \\
x &\mathrel{+}= v_x\,dt, \quad y \mathrel{+}= v_y\,dt \\
\text{fuel} &\mathrel{-}= (ay \cdot \text{burn\_main} + |ax| \cdot \text{burn\_side})\,dt
\end{aligned}
$$

Integration is semi-implicit (symplectic) Euler: velocity updates before position. Fuel at zero zeros thrust authority, so the lander free-falls. `wind(t)` is the per-tick horizontal disturbance described in **Difficulty model** below; it enters the lateral acceleration exactly like a side-thrust offset the player has to cancel.

**Ground contact and outcome.** Contact happens when `y - lander_radius ≤ ground_y(x)`, where `ground_y` linearly interpolates the terrain polyline. The lander **lands** when its footprint sits fully on a pad and both speeds are under the limits:

$$
(x - \text{half\_w}) \ge \text{pad}_L \;\wedge\; (x + \text{half\_w}) \le \text{pad}_R \;\wedge\; |v_x| \le \text{land\_vx\_max} \;\wedge\; |v_y| \le \text{land\_vy\_max}
$$

Otherwise it **crashes**. Impact speeds are recorded for the HUD.

### Difficulty model

The PoC is tuned to be hard for a novice human yet solvable for the planned expert policy. Difficulty comes from five sources, every one of them exposed in `observation()` so the expert can counter it (an unobservable disturbance would be unfair to the expert, not just the human):

1. **Tight landing tolerances.** `land_vx_max = 12`, `land_vy_max = 18`. The soft-land window is narrow, so sloppy approaches crash.
2. **Small, randomized pads.** Pads are ~50–64 px wide with a 32 px footprint requirement, leaving an alignment window as small as ~18 px. Each attempt jitters pad center and width (`PadSpec.center_jitter` / `width_jitter`), so the player cannot memorize one approach.
3. **Reduced thrust authority.** `main_accel = 64` gives a hover ratio `gravity/main_accel = 0.50`: half of full thrust merely holds altitude, so there is little vertical margin. Thrust is deliberately *not* crippled further, since starving thrust produces frustration, not skill.
4. **Tight fuel budget.** `start_fuel = 0.65`, roughly 1.6× the expert's optimal burn, so wasteful flying runs the tank dry before touchdown.
5. **Observable wind.** A per-episode constant `w0 ~ U(-base_max, base_max)` plus a smooth sinusoidal gust, clamped to `±(wind_authority_frac · side_accel) = ±11.7` so it is always counterable. Wind enters `acc_x` and is reported in `state.wind` (and bounded by `params.wind_max`).

Courses form a difficulty gradient (`_COURSES`, `physics.py:92`):

| Course | Pads | Wind `base_max` | Distinguishing feature |
|---|---|---|---|
| `classic` | 1 (64 px, center 0.50) | 3.0 | flat-ish terrain, gentlest wind |
| `twin` | 2 (56 px, 0.28 / 0.74) | 5.0 | pad **selection** ambiguity, tighter pads |
| `ridge` | 1 (64 px, center 0.70) | 6.0 | **pinnacle**: the pad is a raised platform over a valley, so undershooting the approach drops into the valley |

### Tuning knobs (`LanderParams`, `physics.py:37`)

| Param | Value | Raise it to... |
|---|---|---|
| `gravity` | 32.0 | make descent harder |
| `main_accel` | 64.0 | give more vertical authority (hover thrust ≈ `gravity/main_accel` ≈ 0.50) |
| `side_accel` | 26.0 | make lateral moves snappier (also raises the wind clamp) |
| `fuel_burn_main` / `fuel_burn_side` | 0.085 / 0.05 | tighten the fuel budget |
| `start_fuel` | 0.65 | loosen the fuel budget |
| `land_vx_max` / `land_vy_max` | 12 / 18 | widen the soft-land window |
| `lander_radius` / `lander_half_width` | 13 / 16 | change collision and pad-fit margins |
| `wind_authority_frac` | 0.45 | raise the wind clamp (fraction of `side_accel`) |

The winnability harness (`harness.py`) is the gate after any change here: an alignment-gated expert controller, acting only on the 9-vector observation, must land ≥ 90% on every course, while two naive strategies (hover-and-drop, late-brake) must stay ≤ 25%. Current result over 200 seeds/course: expert **100% / 100% / 95.5%** (classic / twin / ridge), both naive strategies **0%** everywhere. The expert/naive gap is the evidence the design is novice-hard and expert-solvable.

---

## Client rendering pipeline

`net.js` keeps the two most recent `state` snapshots. `main.js` runs a `requestAnimationFrame` loop that calls `interp(prev, latest)` to lerp position between them, which smooths over the small gap between the 60 Hz server and the display refresh. On localhost the buffer is roughly one frame, so the result tracks the server closely. Input goes the other way on a separate 60 Hz `setInterval` that reads the joystick and sends one `input` message per tick.

Client-side prediction is deferred. Adding it means porting `physics.step` to JS and reconciling against server snapshots inside `net.js`. The README and the Phase 2 plan flag this as a post-PoC item, since localhost latency does not need it.

---

## Extension recipes

### Add a terrain course
1. Add an entry to `_COURSES` in `physics.py:92`: a `CourseProfile` with a list of `PadSpec(center, width, y, center_jitter, width_jitter)` (one per pad), a `WindProfile(base_max, gust_amp, ...)`, and the `pinnacle` flag. `_build_terrain` reads these to lay out the polyline and pads.
2. Add a button in `index.html` with `data-terrain="your_id"`. The client reads terrain and pads from the `init` message, so no other client change is needed.
3. Run `harness.py` to confirm the expert still clears the 90% gate on the new course.

### Drop in the RL expert and coaching
1. Implement `CoachSeam.advise` (`game.py:30`): load the policy once, return `a_E = policy(env.observation())` and `alpha` from a blend schedule. Set `enabled = True`.
2. Emit `text` and `cues` from `advise` when you want on-screen guidance, then render them in `hud.updateCoach`.
3. Nothing in `tick` or `physics` changes. Train the policy against `LunarLanderEnv` directly.

### Add a wire field or message type
1. Add or edit a builder in `protocol.py`.
2. For inbound types, handle them in `parse_client_message` (`protocol.py:71`) and send from `app.reader`.
3. For outbound types, send from `app.game_loop` and add a case to the `net.js` `onmessage` switch, then consume it in `hud.js` or `render.js`.

### Tune difficulty
Edit `LanderParams` or a `CourseProfile` (see **Difficulty model**), then run the winnability harness. Keep hover thrust (`gravity/main_accel`, currently 0.50) under about 0.6 so the player keeps vertical headroom, and keep `wind_authority_frac` < 1 so wind stays counterable.

---

## Gotchas

- **Never simulate physics on the client.** It breaks parity and defeats the architecture. The client reads state; it does not compute it.
- **World `y` is up; canvas `y` is down.** Flip only in `render._cy`. Keep state in world coordinates.
- **Keep `/ws` registered before the static mount** (`app.py:87`). The catch-all static mount at `/` would otherwise shadow the socket route.
- **`seq` must stay monotonic** from `net.js`; the server drops anything older than the last seen `seq`.
- **`fuel = 0` means no thrust.** Free fall is intended, not a bug.
- **`observation()` and `reward()` are the RL contract**, not game-UI helpers. The HUD reads the raw `state` message instead. Leave the RL surface alone unless you are working on training.

---

## Verification

Run from `poc/server` with the venv active.

```bash
# 1. Winnability gate (expert >= 90% AND naive <= 25% on every course)
PYTHONPATH=. .venv/bin/python harness.py

# 2. Start the server
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000

# 3. WebSocket end-to-end (separate shell): expect init -> state stream -> coach -> reset
.venv/bin/python - <<'PY'
import asyncio, json, websockets
async def main():
    async with websockets.connect("ws://127.0.0.1:8000/ws") as ws:
        print(json.loads(await ws.recv())["type"])  # init
        for _ in range(3): print(json.loads(await ws.recv())["type"])  # state/coach
asyncio.run(main())
PY

# 4. Assets serve (expect 200 for each)
for p in / styles.css src/main.js; do curl -s -o /dev/null -w "%{http_code} $p\n" "http://127.0.0.1:8000/$p"; done

# 5. Headless screenshot (Chrome present at /usr/bin/google-chrome)
google-chrome --headless=new --disable-gpu --no-sandbox --virtual-time-budget=2500 \
  --window-size=1280,800 --screenshot=screenshot.png "http://127.0.0.1:8000/"
```

JS modules carry ES `import`, so syntax-check them as modules: `cp src/net.js /tmp/x.mjs && node --check /tmp/x.mjs`.

> [!warning] Headless-only environment
> This runtime has no interactive browser, so the joystick and a live landing were not click-tested in-session. The screenshot, the WebSocket E2E, and the physics harness stand in for it. Open `http://localhost:8000` to fly it for real.

---

## Roadmap hooks (staged depth)

The PoC ships the first layer of "go for depth": a fuel budget (meso resource management), multiple pads (macro pad selection), three terrain courses (the transfer-course hook for the eval), randomized pads, and an observable wind field. Designed-for but staged after approval: multi-leg missions, payoff-weighted pads, the eval modes (control-scaffolding vs. [[rule-based-fading|RBF]] vs. [[minimally-invasive-assistance|MIA]]), telemetry storage, a binary protocol, and leaderboards. See [[open-questions]] and [[methodology-critique]] for why meso and macro depth carry the theory thread.

## Cross-links

- Mechanism this serves: [[learning-to-coach]], [[blending-policy]], [[continuous-control]]
- Why Lunar Lander: [[game-selection-report]], [[game-requirements]]
- How to run it: [README.md](README.md)
