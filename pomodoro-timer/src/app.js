// Pomodoro Timer - Frontend Logic
const { invoke } = window.__TAURI__.core;
const { sendNotification, isPermissionGranted, requestPermission } = window.__TAURI__.notification;

// === Constants ===
const PHASE_DURATION_SECS = {
  work: 25 * 60,
  short_break: 5 * 60,
  long_break: 15 * 60,
};
const PHASE_LABEL = {
  work: "专注 · FOCUS",
  short_break: "短休息 · SHORT BREAK",
  long_break: "长休息 · LONG BREAK",
};
const CIRC = 2 * Math.PI * 108; // ≈ 678.58

// === State ===
let state = {
  phase: "work",
  remaining: PHASE_DURATION_SECS.work,
  running: false,
  cycleCount: 0,
  totalCycles: 0,
  config: {
    work: 25,
    short_break: 5,
    long_break: 15,
    long_break_interval: 4,
    always_on_top: true,
    theme: "dark",
  },
};
let stats = {
  total_pomodoros: 0,
  total_focus_minutes: 0,
  days: {},
};
let tickTimer = null;

// === DOM Elements ===
const phaseLabel = document.getElementById("phase-label");
const timeDisplay = document.getElementById("time-display");
const cycleDisplay = document.getElementById("cycle-display");
const statsBar = document.getElementById("stats-bar");
const ringProgress = document.getElementById("ring-progress");
const settingsPanel = document.getElementById("settings-panel");
const settingsToggle = document.getElementById("settings-toggle");

const btnStart = document.getElementById("btn-start");
const btnPause = document.getElementById("btn-pause");
const btnSkip = document.getElementById("btn-skip");
const btnReset = document.getElementById("btn-reset");
const btnSaveSettings = document.getElementById("btn-save-settings");
const btnResetCycles = document.getElementById("btn-reset-cycles");

// === Initialization ===
async function init() {
  try {
    state.config = await invoke("load_config");
    stats = await invoke("load_stats");

    // Apply config to state
    state.remaining = PHASE_DURATION_SECS[state.phase];

    // Apply theme
    document.body.dataset.theme = state.config.theme;
    document.body.dataset.phase = state.phase;
  } catch (e) {
    console.error("Failed to load config:", e);
  }

  // Populate settings fields
  document.getElementById("cfg-work").value = state.config.work;
  document.getElementById("cfg-short-break").value = state.config.short_break;
  document.getElementById("cfg-long-break").value = state.config.long_break;
  document.getElementById("cfg-interval").value = state.config.long_break_interval;
  document.getElementById("cfg-ontop").checked = state.config.always_on_top;
  document.getElementById("cfg-theme").value = state.config.theme;

  render();
}

// === Timer Actions ===
function start() {
  if (state.running || state.remaining <= 0) return;
  state.running = true;
  startTicking();
  render();
}

function pause() {
  if (!state.running) return;
  state.running = false;
  stopTicking();
  render();
}

function reset() {
  stopTicking();
  state.phase = "work";
  state.remaining = PHASE_DURATION_SECS.work;
  state.running = false;
  document.body.dataset.phase = state.phase;
  render();
}

function skip() {
  stopTicking();
  advancePhase();
  render();
}

function resetCycles() {
  state.cycleCount = 0;
  state.totalCycles = 0;
  saveStats();
  render();
}

// === Tick Loop ===
function startTicking() {
  if (tickTimer) return;
  tickTimer = setInterval(tick, 1000);
}

function stopTicking() {
  if (tickTimer) {
    clearInterval(tickTimer);
    tickTimer = null;
  }
}

function tick() {
  if (!state.running || state.remaining <= 0) return;

  state.remaining--;
  const completed = state.remaining <= 0;

  if (completed) {
    advancePhase();
    onPhaseComplete();
  }

  render(completed);
}

function advancePhase() {
  stopTicking();

  if (state.phase === "work") {
    state.cycleCount++;
    state.totalCycles++;

    if (state.cycleCount >= state.config.long_break_interval) {
      state.phase = "long_break";
      state.cycleCount = 0;
    } else {
      state.phase = "short_break";
    }
  } else {
    state.phase = "work";
  }

  state.remaining = PHASE_DURATION_SECS[state.phase];
  state.running = false;
  document.body.dataset.phase = state.phase;
}

// === Phase Completion ===
async function onPhaseComplete() {
  if (state.phase !== "work") {
    // We just transitioned TO work from break, so a pomodoro was completed
    const mins = state.config.work;
    stats.total_pomodoros++;
    stats.total_focus_minutes += mins;

    const today = new Date().toISOString().split("T")[0];
    stats.days[today] = (stats.days[today] || 0) + 1;

    await saveStats();
  }

  const titles = {
    short_break: "专注完成！休息一下吧 💪",
    long_break: "专注完成！来个长休息 🎉",
    work: "休息结束，继续专注！",
  };
  const messages = {
    short_break: "干得不错，休息 5 分钟",
    long_break: "本轮结束，休息 15 分钟",
    work: "开始新的番茄吧",
  };

  const title = titles[state.phase] || "时间到！";
  const message = messages[state.phase] || "";

  await notify(title, message);
}

// === Notifications ===
async function notify(title, body) {
  try {
    let granted = await isPermissionGranted();
    if (!granted) {
      const perm = await requestPermission();
      granted = perm === "granted";
    }
    if (granted) {
      await sendNotification({ title: `🍅 ${title}`, body });
    }
  } catch (e) {
    console.warn("Notification failed:", e);
  }
}

// === Rendering ===
function render(completed = false) {
  // Time
  const m = Math.floor(state.remaining / 60);
  const s = state.remaining % 60;
  timeDisplay.textContent = `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;

  // Phase label
  phaseLabel.textContent = PHASE_LABEL[state.phase];

  // Progress ring
  const totalSecs = PHASE_DURATION_SECS[state.phase];
  const progress = state.remaining > 0 ? 1 - state.remaining / totalSecs : 1;
  const offset = CIRC * (1 - progress);
  ringProgress.style.strokeDashoffset = offset;

  // Cycle display
  const dots = Array.from({ length: 5 }, (_, i) =>
    i < state.totalCycles % 5 ? "🍅" : "·"
  ).join("  ");
  cycleDisplay.textContent = `完成 ${state.totalCycles} 个番茄  ${dots}`;

  // Stats bar
  const today = new Date().toISOString().split("T")[0];
  const todayCount = stats.days[today] || 0;
  statsBar.textContent = `今日 ${todayCount} 个 | 总计 ${stats.total_pomodoros} 个 | ${stats.total_focus_minutes} 分钟专注`;

  // Button states
  btnStart.disabled = state.running;
  btnPause.disabled = !state.running;

  // Window title
  document.title = state.running
    ? `${timeDisplay.textContent}  ${PHASE_LABEL[state.phase].split(" ")[0]}  —  番茄钟`
    : "番茄钟";
}

// === Settings ===
function toggleSettings() {
  const isHidden = settingsPanel.classList.contains("hidden");
  if (isHidden) {
    settingsPanel.classList.remove("hidden");
  } else {
    settingsPanel.classList.add("hidden");
  }
}

async function saveSettings() {
  const newConfig = {
    work: parseInt(document.getElementById("cfg-work").value) || 25,
    short_break: parseInt(document.getElementById("cfg-short-break").value) || 5,
    long_break: parseInt(document.getElementById("cfg-long-break").value) || 15,
    long_break_interval: parseInt(document.getElementById("cfg-interval").value) || 4,
    always_on_top: document.getElementById("cfg-ontop").checked,
    theme: document.getElementById("cfg-theme").value,
  };

  state.config = newConfig;
  await invoke("save_config", { config: newConfig });

  // Apply always_on_top
  try {
    await invoke("set_always_on_top", { onTop: newConfig.always_on_top });
  } catch (e) {
    console.warn("Failed to set always on top:", e);
  }

  // Apply theme if changed
  document.body.dataset.theme = newConfig.theme;

  // Update remaining time for current phase
  state.remaining = PHASE_DURATION_SECS[state.phase];

  render();
  alert("设置已保存 ✅");
}

async function saveStats() {
  try {
    await invoke("save_stats", { stats });
  } catch (e) {
    console.warn("Failed to save stats:", e);
  }
}

// === Event Listeners ===
btnStart.addEventListener("click", start);
btnPause.addEventListener("click", pause);
btnSkip.addEventListener("click", skip);
btnReset.addEventListener("click", reset);
btnSaveSettings.addEventListener("click", saveSettings);
btnResetCycles.addEventListener("click", resetCycles);
settingsToggle.addEventListener("click", toggleSettings);

// Keyboard shortcuts
document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && !e.target.matches("input, button")) {
    e.preventDefault();
    state.running ? pause() : start();
  }
  if (e.code === "Escape") {
    reset();
  }
  if (e.ctrlKey && e.code === "KeyQ") {
    window.close();
  }
});

// Start
init();