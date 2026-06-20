// WebSocket transport: sends joystick input, receives authoritative state.
// Keeps the two most recent state snapshots so render.js can interpolate.

export class Net {
  constructor({ onInit, onState, onCoach, onStatus }) {
    this.onInit = onInit;
    this.onState = onState;
    this.onCoach = onCoach;
    this.onStatus = onStatus;
    this.ws = null;
    this.seq = 0;
    this.prev = null; // previous state snapshot (for interpolation)
    this.latest = null; // latest state snapshot
  }

  connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${location.host}/ws`;
    this.ws = new WebSocket(url);

    this.ws.onopen = () => this.onStatus?.("online");
    this.ws.onclose = () => {
      this.onStatus?.("offline");
      setTimeout(() => this.connect(), 1000); // auto-reconnect
    };
    this.ws.onerror = () => this.onStatus?.("offline");

    this.ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      switch (msg.type) {
        case "init":
          this.prev = this.latest = null;
          this.onInit?.(msg);
          break;
        case "state":
          this.prev = this.latest;
          this.latest = { ...msg, _recv: performance.now() };
          this.onState?.(this.latest);
          break;
        case "coach":
          this.onCoach?.(msg);
          break;
      }
    };
  }

  get connected() {
    return this.ws && this.ws.readyState === WebSocket.OPEN;
  }

  sendInput(ax, ay) {
    if (!this.connected) return;
    this.ws.send(JSON.stringify({
      type: "input", ax, ay, seq: ++this.seq, t: Date.now(),
    }));
  }

  sendReset(terrainId) {
    if (!this.connected) return;
    this.ws.send(JSON.stringify({ type: "reset", terrain_id: terrainId ?? null }));
  }
}
