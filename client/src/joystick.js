// Virtual 2-axis joystick (touch + mouse) with keyboard fallback.
// Output contract (matches the server action space):
//     ax in [-1, 1]  lateral thrust
//     ay in [ 0, 1]  main thrust (up only)
// Vertical convention: pushing the knob UP commands main thrust.

export class Joystick {
  constructor(rootEl, knobEl) {
    this.root = rootEl;
    this.knob = knobEl;
    this.ax = 0;
    this.ay = 0;
    this.maxR = 46; // knob travel radius (px)
    this.active = false;
    this.keys = new Set();
    this._bindPointer();
    this._bindKeyboard();
  }

  _bindPointer() {
    const start = (e) => { this.active = true; this._move(e); e.preventDefault(); };
    const move = (e) => { if (this.active) { this._move(e); e.preventDefault(); } };
    const end = (e) => { this.active = false; this._reset(); e.preventDefault(); };

    this.root.addEventListener("touchstart", start, { passive: false });
    this.root.addEventListener("touchmove", move, { passive: false });
    this.root.addEventListener("touchend", end, { passive: false });
    this.root.addEventListener("touchcancel", end, { passive: false });
    this.root.addEventListener("mousedown", start);
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", end);
  }

  _move(e) {
    const rect = this.root.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    const pt = e.touches ? e.touches[0] : e;
    let dx = pt.clientX - cx;
    let dy = pt.clientY - cy;
    const dist = Math.hypot(dx, dy);
    if (dist > this.maxR) { dx *= this.maxR / dist; dy *= this.maxR / dist; }
    this.knob.style.transform = `translate(${dx}px, ${dy}px)`;
    this.ax = clamp(dx / this.maxR, -1, 1);
    this.ay = clamp(-dy / this.maxR, 0, 1); // up = thrust
  }

  _reset() {
    this.knob.style.transform = "translate(0,0)";
    this.ax = 0; this.ay = 0;
  }

  _bindKeyboard() {
    const KEYS = new Set(["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown",
      "a", "d", "w", " "]);
    window.addEventListener("keydown", (e) => {
      if (KEYS.has(e.key)) { this.keys.add(e.key); e.preventDefault(); }
    });
    window.addEventListener("keyup", (e) => this.keys.delete(e.key));
  }

  // Resolved action: pointer if active, else keyboard.
  read() {
    if (this.active) return { ax: this.ax, ay: this.ay };
    let ax = 0, ay = 0;
    if (this.keys.has("ArrowLeft") || this.keys.has("a")) ax -= 1;
    if (this.keys.has("ArrowRight") || this.keys.has("d")) ax += 1;
    if (this.keys.has("ArrowUp") || this.keys.has("w") || this.keys.has(" ")) ay = 1;
    return { ax, ay };
  }
}

function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }
