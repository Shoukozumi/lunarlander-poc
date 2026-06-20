"""
FastAPI app: serves the thin client and hosts the authoritative game loop.

Architecture (server-authoritative, FPS-style netcode):
    - The browser is a thin renderer: it sends joystick input and draws state.
    - This server runs the ONE physics engine at a fixed 60 Hz. Because the
      client never simulates physics, there is nothing to mismatch — dynamics
      parity with the future RL training env is automatic by construction.
    - The same per-tick path is where the L2C coaching policy will run later
      (see game.GameSession.tick -> CoachSeam).

Run locally:
    uvicorn app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from game import GameSession
from protocol import (
    init_message,
    state_message,
    coach_message,
    parse_client_message,
)

app = FastAPI(title="L2C Lunar Lander PoC")

CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    session = GameSession()
    await ws.send_json(init_message(session))

    stop = asyncio.Event()

    async def reader() -> None:
        """Drain inbound client messages (input + reset)."""
        try:
            while not stop.is_set():
                msg = await ws.receive_json()
                event = parse_client_message(msg, session)
                if event == "reset":
                    await ws.send_json(init_message(session))
        except (WebSocketDisconnect, RuntimeError):
            stop.set()

    async def game_loop() -> None:
        """Authoritative fixed-timestep simulation + state broadcast."""
        dt = session.env.dt
        next_t = time.perf_counter()
        try:
            while not stop.is_set():
                session.tick()
                await ws.send_json(state_message(session))
                # coach channel is reserved/inert; sent so the client wiring
                # is exercised end-to-end even in the PoC
                await ws.send_json(coach_message(session))

                next_t += dt
                delay = next_t - time.perf_counter()
                if delay > 0:
                    await asyncio.sleep(delay)
                else:
                    next_t = time.perf_counter()  # we fell behind; resync
        except (WebSocketDisconnect, RuntimeError):
            stop.set()

    reader_task = asyncio.create_task(reader())
    try:
        await game_loop()
    finally:
        stop.set()
        reader_task.cancel()


# Static client mounted LAST so the /ws route above wins path matching.
app.mount("/", StaticFiles(directory=str(CLIENT_DIR), html=True), name="client")
