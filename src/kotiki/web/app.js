"use strict";

const joinForm = document.querySelector("#join-form");
const joinStatus = document.querySelector("#join-status");
const fieldStatus = document.querySelector("#field-status");
const fieldSize = document.querySelector("#field-size");
const canvas = document.querySelector("#field");
const context = canvas.getContext("2d");
const cellDetails = document.querySelector("#cell-details");
const colorSelect = document.querySelector("#color");
const placeButton = document.querySelector("#place-cat");

let boardSize = 0;
let cellPixels = 1;
let cats = [];
let player = null;
let selectedCell = null;
let hoveredCell = null;
let cooldownTimer = null;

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

  const activeCell = hoveredCell || selectedCell;
  if (activeCell) {
    context.fillStyle = "#ffffff70";
    context.fillRect(
      activeCell.x * cellPixels,
      activeCell.y * cellPixels,
      cellPixels,
      cellPixels,
    );
    if (cellPixels > 2) {
      context.strokeStyle = "#29251f";
      context.lineWidth = 1;
      context.strokeRect(
        activeCell.x * cellPixels + 0.5,
        activeCell.y * cellPixels + 0.5,
        cellPixels - 1,
        cellPixels - 1,
      );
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
    player = await response.json();
    joinStatus.textContent = `Joined as ${player.name} on the ${player.team} team.`;
    placeButton.disabled = false;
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

canvas.addEventListener("pointerdown", (event) => {
  const cell = cellAtPointer(event);
  if (cell) showCell(cell);
});

canvas.addEventListener("keydown", (event) => {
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

placeButton.addEventListener("click", async () => {
  if (!player || !selectedCell) {
    joinStatus.textContent = "Join the game and select a cell before placing a cat.";
    return;
  }
  placeButton.disabled = true;
  joinStatus.textContent = "Placing cat…";
  try {
    const response = await fetch("/api/cats", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...selectedCell, color: colorSelect.value }),
    });
    if (response.status === 401) {
      player = null;
      placeButton.disabled = true;
      joinStatus.textContent = "Your session expired. Join again to continue placing cats.";
      return;
    }
    if (response.status === 429) {
      const retryAfter = Number(response.headers.get("Retry-After")) || 1;
      joinStatus.textContent = `Please wait ${retryAfter} second${retryAfter === 1 ? "" : "s"} before placing another cat.`;
      window.clearTimeout(cooldownTimer);
      cooldownTimer = window.setTimeout(() => {
        cooldownTimer = null;
        placeButton.disabled = false;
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
    if (cooldownTimer === null) placeButton.disabled = !player;
  }
});

void readField();
