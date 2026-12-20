"use strict";

const joinForm = document.querySelector("#join-form");
const joinStatus = document.querySelector("#join-status");
const fieldStatus = document.querySelector("#field-status");
const fieldSize = document.querySelector("#field-size");
const canvas = document.querySelector("#field");
const context = canvas.getContext("2d");
const cellDetails = document.querySelector("#cell-details");
const colorSelect = document.querySelector("#color");
const liveFieldEnabled = canvas.dataset.broadcast === "enabled" && typeof EventSource !== "undefined";

let boardSize = 0;
let cellPixels = 1;
let cats = [];
let player = null;
let selectedCell = null;
let hoveredCell = null;
let cooldownTimer = null;
let fieldPollTimer = null;
let fieldRetryTimer = null;
let readingField = false;
let fieldRefreshRequested = false;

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
    return true;
  } catch {
    fieldStatus.textContent = "Could not refresh the field. Showing the last successful snapshot; retrying…";
    return false;
  }
}

async function refreshField() {
  fieldRefreshRequested = true;
  if (readingField) return;
  window.clearTimeout(fieldRetryTimer);
  fieldRetryTimer = null;
  readingField = true;
  try {
    do {
      fieldRefreshRequested = false;
      const updated = await readField();
      if (!updated && fieldPollTimer === null && !fieldRefreshRequested) {
        fieldRetryTimer = window.setTimeout(refreshField, 1000);
      }
    } while (fieldRefreshRequested);
  } finally {
    readingField = false;
  }
}

function startFieldPolling() {
  if (fieldPollTimer === null) {
    fieldPollTimer = window.setInterval(refreshField, 1000);
    void refreshField();
  }
}

function connectFieldStream() {
  const stream = new EventSource("/api/events/field");
  stream.onopen = () => {
    window.clearInterval(fieldPollTimer);
    fieldPollTimer = null;
  };
  stream.onmessage = refreshField;
  stream.addEventListener("snapshot-required", refreshField);
  stream.onerror = () => {
    startFieldPolling();
    if (stream.readyState === EventSource.CLOSED) {
      window.setTimeout(connectFieldStream, 1000);
    }
  };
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
    if (liveFieldEnabled) {
      if (response.headers.get("X-Field-Update-Published") !== "true") {
        void refreshField();
      }
    } else {
      cats = cats.filter((cat) => cat.x !== placedCat.x || cat.y !== placedCat.y);
      cats.push(placedCat);
      drawField();
      updateDetails(selectedCell);
    }
    joinStatus.textContent = `Cat placed for the ${placedCat.team} team.`;
  } catch (error) {
    joinStatus.textContent = error instanceof Error ? error.message : "Could not place the cat.";
  } finally {
    placing = false;
  }
}

void restoreSession();
if (liveFieldEnabled) {
  connectFieldStream();
} else {
  startFieldPolling();
}
