// Canvas renderer. Draws in world coordinates (1000x700) with the y-axis
// flipped for the screen (world y-up -> canvas y-down).

export class Renderer {
  constructor(canvas) {
    this.cv = canvas;
    this.ctx = canvas.getContext("2d");
    this.W = canvas.width;
    this.H = canvas.height;
    this.init = null;          // {world, terrain, pads, params}
    this.stars = this._makeStars(90);
    this.dust = this._makeDust(40);
  }

  setInit(initMsg) {
    this.init = initMsg;
    this.W = initMsg.world.width;
    this.H = initMsg.world.height;
    this.cv.width = this.W;
    this.cv.height = this.H;
  }

  _makeStars(n) {
    const s = [];
    for (let i = 0; i < n; i++) {
      s.push({ x: Math.random(), y: Math.random() * 0.7, r: Math.random() * 1.4 + 0.3 });
    }
    return s;
  }

  _makeDust(n) {
    const d = [];
    for (let i = 0; i < n; i++) {
      d.push({ x: Math.random(), y: 0.15 + Math.random() * 0.75,
        r: Math.random() * 1.1 + 0.4, s: 0.4 + Math.random() * 0.8 });
    }
    return d;
  }

  // world y -> canvas y
  _cy(y) { return this.H - y; }

  render(state) {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.W, this.H);
    this._drawSky();
    this._drawDust(state ? (state.wind || 0) : 0);
    if (!this.init) return;
    this._drawTerrain();
    this._drawPads();
    if (state) this._drawLander(state);
  }

  // Faint particles that stream sideways with the wind — a "feel" cue, not state.
  _drawDust(wind) {
    const ctx = this.ctx;
    const drift = (wind / 22) * 0.011;   // wind as fraction of lateral authority
    if (Math.abs(drift) < 1e-5) return;
    ctx.fillStyle = "#9fb4d8";
    for (const p of this.dust) {
      p.x += drift * p.s;
      if (p.x > 1.04) p.x -= 1.08;
      if (p.x < -0.04) p.x += 1.08;
      ctx.globalAlpha = 0.10 + p.r * 0.06;
      ctx.beginPath();
      ctx.arc(p.x * this.W, p.y * this.H, p.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  _drawSky() {
    const ctx = this.ctx;
    const g = ctx.createLinearGradient(0, 0, 0, this.H);
    g.addColorStop(0, "#0a1424");
    g.addColorStop(1, "#05080f");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, this.W, this.H);
    ctx.fillStyle = "#cdd9f0";
    for (const st of this.stars) {
      ctx.globalAlpha = 0.5 + st.r * 0.3;
      ctx.beginPath();
      ctx.arc(st.x * this.W, st.y * this.H, st.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  _drawTerrain() {
    const ctx = this.ctx;
    const t = this.init.terrain;
    ctx.beginPath();
    ctx.moveTo(t[0][0], this._cy(t[0][1]));
    for (let i = 1; i < t.length; i++) ctx.lineTo(t[i][0], this._cy(t[i][1]));
    ctx.lineTo(this.W, this.H);
    ctx.lineTo(0, this.H);
    ctx.closePath();
    const g = ctx.createLinearGradient(0, this._cy(this.H * 0.4), 0, this.H);
    g.addColorStop(0, "#2a3550");
    g.addColorStop(1, "#161d2e");
    ctx.fillStyle = g;
    ctx.fill();
    ctx.strokeStyle = "#5cc8ff55";
    ctx.lineWidth = 2;
    ctx.stroke();
  }

  _drawPads() {
    const ctx = this.ctx;
    for (const pad of this.init.pads) {
      const y = this._cy(pad.y);
      ctx.fillStyle = "#4ade80";
      ctx.shadowColor = "#4ade80";
      ctx.shadowBlur = 16;
      ctx.fillRect(pad.x_left, y - 3, pad.x_right - pad.x_left, 6);
      ctx.shadowBlur = 0;
      // beacon legs
      ctx.fillStyle = "#4ade8088";
      ctx.fillRect(pad.x_left, y, 4, 14);
      ctx.fillRect(pad.x_right - 4, y, 4, 14);
    }
  }

  _drawLander(s) {
    const ctx = this.ctx;
    const x = s.x;
    const y = this._cy(s.y);
    const R = (this.init.params?.lander_radius ?? 13);

    // thrust flames (from authoritative thrust echo)
    const th = s.thrust || { ax: 0, ay: 0 };
    if (s.status === "flying") {
      if (th.ay > 0.02) this._flame(x, y + R, 0, 1, th.ay, 7);
      if (th.ax > 0.02) this._flame(x - R, y, -1, 0, th.ax, 5);
      if (th.ax < -0.02) this._flame(x + R, y, 1, 0, -th.ax, 5);
    }

    // body
    ctx.save();
    ctx.translate(x, y);
    const crashed = s.status === "crashed";
    ctx.fillStyle = crashed ? "#ff6b6b" : "#dfe7f7";
    ctx.strokeStyle = crashed ? "#ff9b9b" : "#9fb4d8";
    ctx.lineWidth = 2;
    // capsule body
    ctx.beginPath();
    ctx.ellipse(0, 0, R, R * 0.92, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    // window
    ctx.fillStyle = crashed ? "#7a1f1f" : "#5cc8ff";
    ctx.beginPath();
    ctx.arc(0, -R * 0.18, R * 0.34, 0, Math.PI * 2);
    ctx.fill();
    // legs
    ctx.strokeStyle = crashed ? "#ff9b9b" : "#9fb4d8";
    ctx.beginPath();
    ctx.moveTo(-R * 0.6, R * 0.5); ctx.lineTo(-R * 1.05, R * 1.25);
    ctx.moveTo(R * 0.6, R * 0.5); ctx.lineTo(R * 1.05, R * 1.25);
    ctx.stroke();
    ctx.restore();
  }

  _flame(x, y, dirx, diry, power, baseW) {
    const ctx = this.ctx;
    const len = 8 + power * 34;
    const w = baseW + power * 4;
    ctx.save();
    ctx.translate(x, y);
    ctx.beginPath();
    ctx.moveTo(-w * (1 - Math.abs(dirx)) / 1 - (dirx ? 0 : w), 0);
    // simple triangle flame pointing along (dirx,diry)
    if (diry) { // vertical (downward main thrust)
      ctx.moveTo(-w, 0); ctx.lineTo(w, 0); ctx.lineTo(0, len);
    } else { // horizontal side thrust
      ctx.moveTo(0, -w); ctx.lineTo(0, w); ctx.lineTo(dirx * len, 0);
    }
    ctx.closePath();
    const g = ctx.createLinearGradient(0, 0, dirx * len, diry * len);
    g.addColorStop(0, "#ffd166");
    g.addColorStop(1, "#ff6b6b00");
    ctx.fillStyle = g;
    ctx.fill();
    ctx.restore();
  }
}
