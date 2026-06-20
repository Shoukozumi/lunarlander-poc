// Entry point: wires transport, input, rendering, and HUD together.

import { Net } from "./net.js";
import { Joystick } from "./joystick.js";
import { Renderer } from "./render.js";
import { Hud } from "./hud.js";

const canvas = document.getElementById("game");
const connPill = document.getElementById("conn");

const renderer = new Renderer(canvas);
const hud = new Hud();
const joystick = new Joystick(
  document.getElementById("joystick"),
  document.getElementById("joy-knob"),
);

let currentTerrain = "classic";

const net = new Net({
  onInit: (msg) => {
    renderer.setInit(msg);
    hud.setLimits(msg.params);
    currentTerrain = msg.terrain_id;
    markCourse(currentTerrain);
  },
  onState: (s) => hud.update(s),
  onCoach: (c) => hud.updateCoach(c),
  onStatus: (st) => {
    connPill.textContent = st === "online" ? "connected" : "reconnecting…";
    connPill.className = "conn " + st;
  },
});
net.connect();

// --- input loop: 60 Hz, FPS-style ---
setInterval(() => {
  const { ax, ay } = joystick.read();
  net.sendInput(ax, ay);
}, 1000 / 60);

// --- render loop: rAF with light snapshot interpolation ---
function frame() {
  renderer.render(interp(net.prev, net.latest));
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

function interp(prev, latest) {
  if (!latest) return null;
  if (!prev) return latest;
  const a = Math.min(1, (performance.now() - latest._recv) / (1000 / 60));
  return { ...latest, x: prev.x + (latest.x - prev.x) * a,
    y: prev.y + (latest.y - prev.y) * a };
}

// --- controls ---
document.getElementById("reset").addEventListener("click",
  () => net.sendReset(currentTerrain));

document.querySelectorAll(".course").forEach((btn) => {
  btn.addEventListener("click", () => {
    currentTerrain = btn.dataset.terrain;
    markCourse(currentTerrain);
    net.sendReset(currentTerrain);
  });
});

function markCourse(id) {
  document.querySelectorAll(".course").forEach((b) =>
    b.classList.toggle("active", b.dataset.terrain === id));
}
