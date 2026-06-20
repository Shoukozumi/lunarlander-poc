# L2C Lunar Lander Game — Proof of Concept

A **playable Lunar Lander** built as a **server-authoritative, WebSocket** game:
a Python physics engine runs the game at 60 Hz; the browser is a thin renderer
that sends joystick input and draws the shared state .

## Why server-authoritative

The RL coaching policy will only be hostable on a server node, and it must read
game state and inject scaffolded controls every tick. So the server owns the
**one** physics engine, in Python. The client never simulates physics — which
means **dynamics parity is automatic by construction**, and that same engine
(`server/physics.py`) becomes the RL **training environment** verbatim later.

```
Browser (thin client)                 Python server (FastAPI + uvicorn)
  joystick ──input msgs (a_H)──▶  WebSocket ─▶  60 Hz game loop
  canvas  ◀──── state msgs ─────  broadcast ◀─  authoritative analytic physics
  coach overlay ◀── coach msgs ──  (RESERVED)   coaching seam (RESERVED, inert)
```

The blend the coach will perform later is `a_act = (1-α)·a_H + α·a_E`. In the
PoC that seam runs with `α = 0`, so `a_act = a_H` exactly. See the
`RESERVED COACHING SEAM` block in [`server/game.py`](server/game.py).

## Run locally

```bash
cd server/
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Then open `http://localhost:8000` in a browser.

- **Control:** drag the on-screen joystick (bottom-right). Push **up** to fire the main engine.
- Land **softly** (low `vx` and `vy`, shown green in the HUD) **on a green pad**.
  It is **deliberately hard**: pads are small and randomized, fuel and the
  soft-land window are tight, and an **observable wind** (HUD arrow) pushes you
  sideways.
- Try the **Twin pads** and **Ridge** courses — a difficulty gradient. Twin adds
  pad-selection (meso/macro depth); Ridge is a **pinnacle**, a raised platform
  over a valley, and the transfer-course hook for the eventual eval.

## Control model

Single 2-axis virtual joystick:
`ax ∈ [-1, 1]` lateral, `ay ∈ [0, 1]` main thrust.

## Files

```
poc/
  server/
    physics.py      # authoritative analytic lander — future RL training env
    game.py         # GameSession + RESERVED coaching seam (CoachSeam)
    protocol.py     # JSON message (de)serialization
    app.py          # FastAPI: static client + /ws + 60 Hz async loop
    harness.py      # winnability gate: expert vs. naive controllers
    requirements.txt
  client/
    index.html      # layout incl. RESERVED coaching overlay region
    styles.css
    src/{ net.js, joystick.js, render.js, hud.js, main.js }
  screenshot.png    # headless capture of the running game
  README.md
```