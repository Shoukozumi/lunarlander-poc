// HUD updates: telemetry, fuel, attempt tally, status banner, and the
// (reserved) coaching overlay.

export class Hud {
  constructor() {
    this.vx = document.getElementById("hud-vx");
    this.vy = document.getElementById("hud-vy");
    this.alt = document.getElementById("hud-alt");
    this.windArrow = document.getElementById("wind-arrow");
    this.windMag = document.getElementById("wind-mag");
    this.fuel = document.getElementById("hud-fuel");
    this.landed = document.getElementById("tally-landed");
    this.crashed = document.getElementById("tally-crashed");
    this.impact = document.getElementById("impact");
    this.banner = document.getElementById("banner");
    this.blendFill = document.getElementById("blend-fill");
    this.blendVal = document.getElementById("blend-val");
    this.coachState = document.getElementById("coach-state");
    this.coachBody = document.getElementById("coach-body");
    this.limits = { vx: 24, vy: 34 };
    this.windMaxRef = 10;
    this.groundY = 0;
  }

  setLimits(params) {
    if (!params) return;
    this.limits = { vx: params.land_vx_max, vy: params.land_vy_max };
    if (params.wind_max) this.windMaxRef = params.wind_max;
  }

  update(s) {
    const fast = (v, lim) => Math.abs(v) > lim;
    this.vx.textContent = s.vx.toFixed(1);
    this.vy.textContent = s.vy.toFixed(1);
    this.vx.className =
      "val " + (fast(s.vx, this.limits.vx) ? "danger" : "safe");
    this.vy.className =
      "val " + (fast(s.vy, this.limits.vy) ? "danger" : "safe");
    this.alt.textContent = Math.max(0, Math.round(s.y));
    this._wind(s.wind || 0);
    this.fuel.style.width = (s.fuel * 100).toFixed(1) + "%";

    if (s.attempts) {
      this.landed.textContent = s.attempts.landed;
      this.crashed.textContent = s.attempts.crashed;
    }

    if (s.status === "flying") {
      this.hideBanner();
    } else if (s.status === "landed") {
      this.showBanner("ok", "✓ Soft landing");
      this._impact(s);
    } else if (s.status === "crashed") {
      this.showBanner("bad", "✕ Crashed");
      this._impact(s);
    }
  }

  _wind(w) {
    if (!this.windArrow) return;
    const mag = Math.abs(w);
    const strong = mag > this.windMaxRef * 0.6;
    this.windArrow.textContent = mag < 0.5 ? "·" : w > 0 ? "→" : "←";
    this.windArrow.className =
      "wind-arrow " + (strong ? "danger" : mag < 0.5 ? "calm" : "safe");
    this.windMag.textContent = mag.toFixed(1);
  }

  _impact(s) {
    if (s.impact && s.impact.vx != null) {
      this.impact.textContent = `impact  vx ${s.impact.vx}  ·  vy ${s.impact.vy}`;
    }
  }

  showBanner(kind, text) {
    this.banner.className = "banner " + kind;
    this.banner.textContent = text;
  }
  hideBanner() {
    this.banner.className = "banner hidden";
  }

  // Reserved coaching channel — inert in the PoC.
  updateCoach(c) {
    const a = c.alpha || 0;
    this.blendFill.style.width = (a * 100).toFixed(0) + "%";
    this.blendVal.textContent = a.toFixed(2);
    if (c.text) {
      this.coachState.textContent = "active";
      // (post-approval) render c.text / c.cues here
    } else {
      this.coachState.textContent = "reserved";
    }
  }
}
