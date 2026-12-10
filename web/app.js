"use strict";

const $ = (id) => document.getElementById(id);
const colors = { human: "#91d5aa", infected: "#efc973", zombie: "#f47c60", removed: "#8394ab" };
const presets = {
  baseline: { infection_probability: 0.45, defense_probability: 0.05 },
  spread: { infection_probability: 0.85, defense_probability: 0.01 },
  defense: { infection_probability: 0.45, defense_probability: 0.35 },
};
let current = null;
let running = false;
let busy = false;
let timer = null;
const replay = window.SIMULATION_REPLAY || null;
let replayCursor = 0;

async function api(path, body) {
  if (replay) {
    if (path === "/api/reset") replayCursor = 0;
    if (path === "/api/step") replayCursor = Math.min(replay.frames.length - 1, replayCursor + 1);
    const frame = replay.frames[replayCursor];
    return { ...frame, config: replay.config, history: replay.frames.slice(0, replayCursor + 1).map(f => f.counts) };
  }
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

function message(text, error = false) {
  $("message").textContent = text;
  $("message").classList.toggle("error", error);
}

function percentages() {
  $("infection-value").textContent = `${Math.round(Number($("infection_probability").value) * 100)}%`;
  $("defense-value").textContent = `${Math.round(Number($("defense_probability").value) * 100)}%`;
}

function syncFields(config) {
  for (const [name, value] of Object.entries(config)) {
    const field = $(name);
    if (field) field.value = value;
  }
  percentages();
}

function controls() {
  const finished = current && current.status !== "active";
  $("toggle").textContent = running ? "Pause simulation" : "Start simulation";
  $("toggle").disabled = !current || finished || (busy && !running);
  $("step").disabled = !current || running || busy || finished;
  $("reset").disabled = !current || running || busy;
  $("fields").disabled = !!replay || !current || running || busy;
  $("export").setAttribute("aria-label", `Export population data through tick ${current?.tick || 0}`);
}

function pause() {
  running = false;
  clearTimeout(timer);
  controls();
}

function drawWorld(state) {
  const canvas = $("world"), ctx = canvas.getContext("2d");
  const sx = canvas.width / state.config.width, sy = canvas.height / state.config.height;
  ctx.fillStyle = "#131b17";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.strokeStyle = "#203026";
  ctx.lineWidth = 0.6;
  ctx.beginPath();
  for (let x = 0; x <= state.config.width; x++) { ctx.moveTo(x * sx, 0); ctx.lineTo(x * sx, canvas.height); }
  for (let y = 0; y <= state.config.height; y++) { ctx.moveTo(0, y * sy); ctx.lineTo(canvas.width, y * sy); }
  ctx.stroke();
  // Slight ID-based offsets reveal agents sharing a cell without changing model positions.
  for (const agent of state.agents) {
    const x = (agent.x + 0.5) * sx + ((agent.id % 3) - 1) * 2;
    const y = (agent.y + 0.5) * sy + ((Math.floor(agent.id / 3) % 3) - 1) * 2;
    const radius = Math.max(2, Math.min(sx, sy) * 0.22);
    ctx.fillStyle = colors[agent.state];
    ctx.beginPath();
    if (agent.state === "human") ctx.arc(x, y, radius, 0, Math.PI * 2);
    else if (agent.state === "zombie") ctx.rect(x - radius, y - radius, radius * 2, radius * 2);
    else { ctx.moveTo(x, y - radius - 1); ctx.lineTo(x + radius + 1, y); ctx.lineTo(x, y + radius + 1); ctx.lineTo(x - radius - 1, y); ctx.closePath(); }
    ctx.fill();
  }
}

function drawChart(state) {
  const canvas = $("chart"), ctx = canvas.getContext("2d");
  const pad = { left: 44, right: 16, top: 12, bottom: 32 };
  const w = canvas.width - pad.left - pad.right, h = canvas.height - pad.top - pad.bottom;
  const total = state.config.humans + state.config.zombies;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.font = "17px monospace";
  ctx.fillStyle = "#a2b0a6";
  ctx.strokeStyle = "#303a35";
  for (let i = 0; i <= 3; i++) {
    const y = pad.top + h * i / 3;
    ctx.beginPath(); ctx.moveTo(pad.left, y); ctx.lineTo(pad.left + w, y); ctx.stroke();
    ctx.fillText(String(Math.round(total * (1 - i / 3))), 0, y + 5);
  }
  ctx.fillText("0", pad.left, canvas.height - 6);
  ctx.textAlign = "right";
  ctx.fillText(`${state.config.max_ticks} ticks`, canvas.width - pad.right, canvas.height - 6);
  ctx.textAlign = "left";
  for (const key of Object.keys(colors)) {
    ctx.beginPath(); ctx.strokeStyle = colors[key]; ctx.lineWidth = 2.8;
    state.history.forEach((row, i) => {
      const x = pad.left + w * row.tick / state.config.max_ticks;
      const y = pad.top + h * (1 - row[key] / total);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }
  ctx.lineWidth = 1;
}

function render(state) {
  current = state;
  for (const key of Object.keys(colors)) $(`${key}-count`).textContent = state.counts[key];
  $("tick-label").textContent = `TICK ${String(state.tick).padStart(3, "0")} / ${state.config.max_ticks}`;
  $("field-size").textContent = `${state.config.width} × ${state.config.height} cells · shared occupancy`;
  const labels = { active: running ? "RUNNING" : state.tick ? "PAUSED" : "READY", contained: "CONTAINED", overrun: "OVERRUN", time_limit: "TIME LIMIT" };
  $("status").textContent = labels[state.status];
  drawWorld(state);
  drawChart(state);
  $("events").replaceChildren();
  const words = { infected: "new infection(s)", turned: "infected turned into zombies", defended: "zombie(s) removed by defense", decayed: "zombie(s) decayed" };
  for (const event of state.events.slice(0, 16)) {
    const item = document.createElement("li"), time = document.createElement("time");
    time.textContent = `T${String(event.tick).padStart(3, "0")}`;
    item.append(time, `${event.count} ${words[event.kind]}`);
    $("events").append(item);
  }
  if (!state.events.length) {
    const item = document.createElement("li");
    item.className = "empty"; item.textContent = "Events will appear as the model advances.";
    $("events").append(item);
  }
  if (state.status !== "active") {
    pause();
    message({ contained: "Outbreak contained: no zombies or incubating infections remain.", overrun: "Population overrun: all original humans have turned. The run ends here.", time_limit: "Tick limit reached. Active agents remain; the final outcome is unresolved." }[state.status]);
  } else message(running ? "Agents are acting automatically. Pause to inspect or export this run." : "Ready to observe. Start the simulation or advance one tick at a time.");
  controls();
}

async function step() {
  if (busy || !current || current.status !== "active") return;
  busy = true; controls();
  try { render(await api("/api/step", { count: 1 })); }
  catch (error) { pause(); message(error.message + " Check that the Python server is still running.", true); }
  finally { busy = false; controls(); }
}

async function loop() {
  if (!running) return;
  await step();
  if (running) timer = setTimeout(loop, 1000 / Number($("speed").value));
}

$("toggle").addEventListener("click", () => {
  if (running) { pause(); render(current); }
  else { running = true; render(current); loop(); }
});
$("step").addEventListener("click", step);
$("reset").addEventListener("click", () => reset(current.config));
$("infection_probability").addEventListener("input", percentages);
$("defense_probability").addEventListener("input", percentages);
$("preset").addEventListener("change", () => {
  syncFields({ ...current.config, ...presets[$("preset").value] });
  message("Scenario loaded into settings. Choose Apply & reset to start a new experiment.");
});
$("settings").addEventListener("input", () => {
  message("Settings changed. Choose Apply & reset to use them in a new run.");
});
$("settings").addEventListener("submit", (event) => {
  event.preventDefault();
  const config = { ...current.config };
  for (const [name, value] of new FormData($("settings"))) config[name] = Number(value);
  reset(config);
});

if (replay) {
  document.title = "Zombie Simulation | Saved replay";
  document.querySelector(".section-heading h2").textContent = "Recorded conditions.";
  document.querySelector(".section-heading p").textContent = "A recorded model run. Start the replay to inspect what happened.";
  document.querySelector(".observe-note").textContent = "To run new experiments with different settings, launch python3 stage1.py from the project folder.";
  $("apply").textContent = "Settings fixed in saved replay";
  $("export").addEventListener("click", (event) => {
    event.preventDefault();
    const keys = ["tick", "human", "infected", "zombie", "removed"];
    const rows = [keys.join(","), ...current.history.map(row => keys.map(key => row[key]).join(","))];
    const url = URL.createObjectURL(new Blob([rows.join("\n") + "\n"], { type: "text/csv" }));
    const link = document.createElement("a"); link.href = url; link.download = "population.csv";
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}

async function reset(config) {
  if (busy || running) return;
  busy = true; controls();
  try { const state = await api("/api/reset", config); syncFields(state.config); render(state); }
  catch (error) { message(error.message, true); }
  finally { busy = false; controls(); }
}

api("/api/state").then((state) => { syncFields(state.config); render(state); }).catch((error) => {
  message(error.message + " Start the dashboard with python3 stage1.py.", true);
});
