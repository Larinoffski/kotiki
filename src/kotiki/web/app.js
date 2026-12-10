"use strict";

const joinForm = document.querySelector("#join-form");
const joinStatus = document.querySelector("#join-status");
const fieldStatus = document.querySelector("#field-status");
const fieldSize = document.querySelector("#field-size");
const canvas = document.querySelector("#field");
const context = canvas.getContext("2d");
const cellDetails = document.querySelector("#cell-details");
const colorSelect = document.querySelector("#color");
const leaderboardStatus = document.querySelector("#leaderboard-status");
const placementRate = document.querySelector("#cats-per-second");
const leaderboardPeriods = ["hour", "day", "week"];
const totalFormat = new Intl.NumberFormat();
const rateFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

let boardSize = 0;
let cellPixels = 1;
let cats = [];
let player = null;
let selectedCell = null;
let hoveredCell = null;
let cooldownTimer = null;
let previousHourlySample = null;

let placing = false;

function showJoinedPlayer(session) {
  player = session;
  joinForm.elements.namedItem("name").value = player.name;
  joinForm.elements.namedItem("team").value = player.team;
  joinStatus.textContent = `Joined as ${player.name} on the ${player.team} team.`;
}

async function restoreSession() {
  const joinButton = joinForm.querySelector('button[type="submit"]');
  joinButton.disabled = true;
  joinStatus.textContent = "Checking your session…";
  try {
    const response = await fetch("/api/session", { cache: "no-store" });
    if (response.status === 401) {
      joinStatus.textContent = "Join to place a cat.";
      return;
    }
    if (!response.ok) throw new Error("Session request failed");
    showJoinedPlayer(await response.json());
  } catch {
    joinStatus.textContent = "Could not restore your session. Join to continue.";
  } finally {
    joinButton.disabled = false;
  }
}

function showCell(cell) {
  selectedCell = cell;
  updateDetails(cell);
  drawField();
}

function drawField() {
  if (!boardSize) return;
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "#fffdf8";
  context.fillRect(0, 0, canvas.width, canvas.height);
  for (const cat of cats) {
    context.fillStyle = cat.color;
    context.fillRect(cat.x * cellPixels, cat.y * cellPixels, cellPixels, cellPixels);
  }

  if (hoveredCell) {
    context.fillStyle = "#ffffff70";
    context.fillRect(hoveredCell.x * cellPixels, hoveredCell.y * cellPixels, cellPixels, cellPixels);
  }
  if (selectedCell) {
    context.strokeStyle = "#29251f";
    context.lineWidth = 1;
    const x = selectedCell.x * cellPixels;
    const y = selectedCell.y * cellPixels;
    if (cellPixels === 1) {
      context.strokeRect(x - 0.5, y - 0.5, 2, 2);
    } else {
      context.strokeRect(x + 0.5, y + 0.5, cellPixels - 1, cellPixels - 1);
    }
  }
}

function cellAtPointer(event) {
  const rect = canvas.getBoundingClientRect();
  const x = Math.floor(((event.clientX - rect.left) / rect.width) * boardSize);
  const y = Math.floor(((event.clientY - rect.top) / rect.height) * boardSize);
  if (x < 0 || y < 0 || x >= boardSize || y >= boardSize) return null;
  return { x, y };
}

function updateDetails(cell) {
  if (!cell) return;
  const occupied = cats.find((cat) => cat.x === cell.x && cat.y === cell.y);
  cellDetails.textContent = occupied
    ? `Cell (${cell.x}, ${cell.y}) · ${occupied.team} team`
    : `Cell (${cell.x}, ${cell.y}) · empty`;
}

async function readField() {
  try {
    const response = await fetch("/api/field", { cache: "no-store" });
    if (!response.ok) throw new Error(`Field request failed (${response.status})`);
    const snapshot = await response.json();
    boardSize = snapshot.N;
    cellPixels = snapshot.k;
    cats = snapshot.cats;
    canvas.width = boardSize * cellPixels;
    canvas.height = boardSize * cellPixels;
    fieldSize.textContent = `${boardSize} × ${boardSize}`;
    fieldStatus.textContent = "Field is up to date.";
    drawField();
    updateDetails(hoveredCell || selectedCell);
  } catch {
    fieldStatus.textContent = "Could not refresh the field. Showing the last successful snapshot; retrying…";
  } finally {
    window.setTimeout(readField, 1000);
  }
}

function updatePlacementRate(teams, requestedAt) {
  const hour = Math.floor(Date.now() / 3_600_000);
  if (teams === null || Math.floor(requestedAt / 3_600_000) !== hour) {
    previousHourlySample = null;
    placementRate.textContent = "—";
    return;
  }

  const sample = {
    hour,
    time: performance.now(),
    total: teams.red + teams.blue,
  };
  const previous = previousHourlySample;
  previousHourlySample = sample;
  if (!previous || previous.hour !== sample.hour || sample.total < previous.total) {
    placementRate.textContent = "—";
    return;
  }

  const elapsedSeconds = (sample.time - previous.time) / 1000;
  placementRate.textContent = elapsedSeconds > 0
    ? rateFormat.format((sample.total - previous.total) / elapsedSeconds)
    : "—";
}

async function readLeaderboardPeriod(period) {
  const requestedAt = Date.now();
  let teams;
  try {
    const response = await fetch(`/api/leaderboard?period=${period}`, { cache: "no-store" });
    if (!response.ok) throw new Error("Leaderboard request failed");
    ({ teams } = await response.json());
    if (!Number.isInteger(teams?.red) || !Number.isInteger(teams?.blue)) {
      throw new Error("Invalid leaderboard totals");
    }
  } catch {
    teams = null;
  }

  for (const team of ["red", "blue"]) {
    const cell = document.getElementById(`leaderboard-${team}-${period}`);
    cell.textContent = teams === null ? "—" : totalFormat.format(teams[team]);
  }
  if (period === "hour") updatePlacementRate(teams, requestedAt);
  return teams !== null;
}

async function readLeaderboard() {
  const periodsAvailable = await Promise.all(leaderboardPeriods.map(readLeaderboardPeriod));
  let status = "";
  if (!periodsAvailable.some(Boolean)) {
    status = "Leaderboard unavailable. Retrying…";
  } else if (!periodsAvailable.every(Boolean)) {
    status = "Some totals are unavailable. Retrying…";
  }
  if (leaderboardStatus.textContent !== status) leaderboardStatus.textContent = status;
  window.setTimeout(readLeaderboard, 5000);
}

joinForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(joinForm);
  joinStatus.textContent = "Joining…";
  try {
    const response = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: form.get("name"), team: form.get("team") }),
    });
    if (response.status === 409) {
      joinStatus.textContent = "This browser profile already has a different player session. Use a separate browser profile to join as another player.";
      return;
    }
    if (!response.ok) {
      const result = await response.json();
      throw new Error(result.detail || `Join failed (${response.status})`);
    }
    showJoinedPlayer(await response.json());
  } catch (error) {
    joinStatus.textContent = error instanceof Error ? error.message : "Could not join the game.";
  }
});

canvas.addEventListener("pointermove", (event) => {
  hoveredCell = cellAtPointer(event);
  updateDetails(hoveredCell || selectedCell);
  drawField();
});

canvas.addEventListener("pointerleave", () => {
  hoveredCell = null;
  updateDetails(selectedCell);
  drawField();
});

canvas.addEventListener("click", (event) => {
  const cell = cellAtPointer(event);
  if (!cell) return;
  showCell(cell);
  void placeCat(cell);
});

canvas.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    if (selectedCell && !event.repeat) void placeCat(selectedCell);
    return;
  }
  if (!boardSize || !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  hoveredCell = null;
  const current = selectedCell || { x: 0, y: 0 };
  const delta = {
    ArrowUp: [0, -1],
    ArrowDown: [0, 1],
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0],
  }[event.key];
  showCell({
    x: Math.max(0, Math.min(boardSize - 1, current.x + delta[0])),
    y: Math.max(0, Math.min(boardSize - 1, current.y + delta[1])),
  });
});

async function placeCat(cell) {
  if (placing || cooldownTimer !== null) return;
  if (!player) {
    joinStatus.textContent = "Join to place a cat.";
    return;
  }
  placing = true;
  joinStatus.textContent = "Placing cat…";
  try {
    const response = await fetch("/api/cats", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...cell, color: colorSelect.value }),
    });
    if (response.status === 401) {
      player = null;
      joinStatus.textContent = "Your session expired. Join again to continue placing cats.";
      return;
    }
    if (response.status === 429) {
      const retryAfter = Number(response.headers.get("Retry-After")) || 1;
      joinStatus.textContent = `Please wait ${retryAfter} second${retryAfter === 1 ? "" : "s"} before placing another cat.`;
      window.clearTimeout(cooldownTimer);
      cooldownTimer = window.setTimeout(() => {
        cooldownTimer = null;
        joinStatus.textContent = `Joined as ${player.name} on the ${player.team} team.`;
      }, retryAfter * 1000);
      return;
    }
    if (!response.ok) {
      const result = await response.json();
      throw new Error(result.detail || `Placement failed (${response.status})`);
    }
    const placedCat = await response.json();
    cats = cats.filter((cat) => cat.x !== placedCat.x || cat.y !== placedCat.y);
    cats.push(placedCat);
    drawField();
    updateDetails(selectedCell);
    joinStatus.textContent = `Cat placed for the ${placedCat.team} team.`;
  } catch (error) {
    joinStatus.textContent = error instanceof Error ? error.message : "Could not place the cat.";
  } finally {
    placing = false;
  }
}

void restoreSession();
void readField();
void readLeaderboard();
