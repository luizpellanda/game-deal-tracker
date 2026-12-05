// Shared by the pages that show games: small helpers + the price history panel.
// Load it before the page script (app.js, watchlist.js). It only talks to our API:
//   GET games/{id}/history
// The page needs the history panel markup (ids history, history-title, history-chart, ...).

// Store names for the ids CheapShark uses (from its /stores endpoint).
const STORE_NAMES = {
  1: "Steam",
  2: "GamersGate",
  3: "GreenManGaming",
  7: "GOG",
  11: "Humble Store",
  13: "Uplay",
  15: "Fanatical",
  21: "WinGameStore",
  23: "GameBillet",
  25: "Epic Games Store",
  27: "Gamesplanet",
  30: "IndieGala",
  32: "AllYouPlay",
  35: "DreamGame",
};

const $ = (id) => document.getElementById(id);
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function storeName(storeId) {
  return STORE_NAMES[storeId] || `Store ${storeId}`;
}

// "2026-11-15" -> "Nov 15, 2026", read as UTC so the day never shifts.
function formatDate(isoDate, withYear = true) {
  const date = new Date(`${isoDate}T00:00:00Z`);
  const options = { month: "short", day: "numeric", timeZone: "UTC" };
  if (withYear) {
    options.year = "numeric";
  }
  return date.toLocaleDateString("en-US", options);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

function setStatus(element, text, isError = false) {
  element.textContent = text;
  element.classList.toggle("error", isError);
}

// CheapShark gives small Steam capsules (231 x 87). For Steam games, ask Steam
// for the 460 px header image instead, so the big card cover stays sharp.
function coverUrl(thumbUrl) {
  if (!thumbUrl) {
    return "";
  }
  return thumbUrl.replace(/capsule_(sm_120|231x87)[^/]*\.jpg/, "header.jpg");
}

// A cover <img> that falls back to the small image, then to a plain tile.
function coverImage(thumbUrl) {
  const image = el("img");
  image.alt = "";
  image.loading = "lazy";
  image.decoding = "async";
  image.width = 460;
  image.height = 215;
  image.addEventListener("error", () => {
    if (image.dataset.fallback !== "done" && thumbUrl && image.src !== thumbUrl) {
      image.dataset.fallback = "done";
      image.src = thumbUrl;
    } else {
      image.classList.add("broken");
    }
  });
  const src = coverUrl(thumbUrl);
  if (src) {
    image.src = src;
  } else {
    image.classList.add("broken");
  }
  return image;
}

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    const error = new Error(`Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// ---------------------------------------------------------------------------
// Price history panel
// ---------------------------------------------------------------------------

const historyState = {
  selectedId: null,
  history: null,
  chart: null,
};

// Elements with data-history-id open the panel; the open one is aria-pressed.
function markSelectedGame() {
  for (const node of document.querySelectorAll("[data-history-id]")) {
    node.setAttribute("aria-pressed", String(node.dataset.historyId === String(historyState.selectedId)));
  }
}

// One point per day: the lowest price among all stores, and the normal price.
function groupByDay(rows) {
  const days = new Map();
  for (const row of rows) {
    const day = days.get(row.recorded_on);
    if (!day) {
      days.set(row.recorded_on, {
        date: row.recorded_on,
        lowest: row.sale_price,
        store: row.store_id,
        normal: row.normal_price,
      });
      continue;
    }
    if (row.sale_price < day.lowest) {
      day.lowest = row.sale_price;
      day.store = row.store_id;
    }
    day.normal = Math.max(day.normal, row.normal_price);
  }
  return [...days.values()].sort((a, b) => a.date.localeCompare(b.date));
}

// game: { id, title, discount_percent }
async function showHistory(game) {
  const gameId = game.id;
  historyState.selectedId = gameId;
  markSelectedGame();

  const panel = $("history");
  const area = $("history-chart-area");

  panel.hidden = false;
  $("history-title").textContent = game.title;
  $("history-summary").textContent = "";
  $("history-pill").hidden = true;
  setStatus($("history-status"), "");
  area.style.opacity = "0.5";

  panel.scrollIntoView({ behavior: reducedMotion.matches ? "auto" : "smooth", block: "start" });
  panel.focus({ preventScroll: true });

  try {
    const rows = await getJson(`games/${gameId}/history`);
    if (historyState.selectedId !== gameId) {
      return; // Another game was picked while this one was loading.
    }
    historyState.history = { game, rows, days: groupByDay(rows) };
    area.hidden = false;
    renderHistory();
  } catch (error) {
    if (historyState.selectedId !== gameId) {
      return;
    }
    area.hidden = true;
    const message = error.status === 404
      ? "No prices collected for this game yet. They appear after the next daily collection."
      : "Could not load the price history. Please try again in a minute.";
    setStatus($("history-status"), message, error.status !== 404);
  } finally {
    area.style.opacity = "";
  }
}

function hideHistory() {
  historyState.selectedId = null;
  historyState.history = null;
  $("history").hidden = true;
  markSelectedGame();
}

function renderHistory() {
  const { game, rows, days } = historyState.history;
  const latest = days[days.length - 1];

  $("history-summary").replaceChildren(
    "Lowest today ",
    el("strong", "", money.format(latest.lowest)),
    ` at ${storeName(latest.store)}, normally ${money.format(latest.normal)}.`,
  );

  const pill = $("history-pill");
  if (game.discount_percent > 0) {
    pill.textContent = `−${game.discount_percent}% today`;
    pill.hidden = false;
  }

  const note = $("history-note");
  note.hidden = days.length > 1;
  note.textContent = "Only one day collected so far. The line grows as the daily collector runs.";

  renderTable(rows);
  renderChart();
}

function renderTable(rows) {
  const body = $("history-rows");
  body.replaceChildren();

  const cheapestByDay = new Map();
  for (const row of rows) {
    const best = cheapestByDay.get(row.recorded_on);
    if (best === undefined || row.sale_price < best) {
      cheapestByDay.set(row.recorded_on, row.sale_price);
    }
  }

  const sorted = [...rows].sort((a, b) =>
    b.recorded_on.localeCompare(a.recorded_on) || a.sale_price - b.sale_price);

  for (const row of sorted) {
    const isCheapest = row.sale_price === cheapestByDay.get(row.recorded_on);
    const tr = el("tr", isCheapest ? "cheapest" : "");
    const store = el("td", "", storeName(row.store_id));
    if (isCheapest) {
      store.append(el("span", "tag", "Cheapest"));
    }
    tr.append(
      el("td", "", formatDate(row.recorded_on)),
      store,
      el("td", "num", money.format(row.sale_price)),
      el("td", "num", money.format(row.normal_price)),
    );
    body.append(tr);
  }
}

// Vertical hairline that follows the hovered day.
const crosshair = {
  id: "crosshair",
  afterDatasetsDraw(chartInstance) {
    const active = chartInstance.tooltip?.getActiveElements?.() || [];
    if (active.length === 0) {
      return;
    }
    const { ctx, chartArea: area } = chartInstance;
    const x = active[0].element.x;
    ctx.save();
    ctx.strokeStyle = cssVar("--axis");
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, area.top);
    ctx.lineTo(x, area.bottom);
    ctx.stroke();
    ctx.restore();
  },
};

function renderChart() {
  if (!historyState.history || typeof Chart === "undefined") {
    return;
  }
  const { days } = historyState.history;
  const colors = {
    lowest: cssVar("--series-lowest"),
    normal: cssVar("--series-normal"),
    surface: cssVar("--surface"),
    grid: cssVar("--grid"),
    axis: cssVar("--axis"),
    muted: cssVar("--text-muted"),
    primary: cssVar("--text-primary"),
    secondary: cssVar("--text-secondary"),
  };
  const mono = cssVar("--font-mono");

  const line = (label, values, color, dashed) => ({
    label,
    data: values,
    borderColor: color,
    backgroundColor: color,
    borderWidth: 2,
    borderDash: dashed ? [6, 4] : [],
    borderCapStyle: "round",
    borderJoinStyle: "round",
    pointRadius: dashed ? 0 : 4,
    pointHoverRadius: 6,
    pointBorderWidth: 2,
    pointBorderColor: colors.surface,
    pointHitRadius: 12,
    tension: 0,
  });

  const data = {
    labels: days.map((day) => formatDate(day.date, false)),
    datasets: [
      line("Lowest price", days.map((day) => day.lowest), colors.lowest, false),
      line("Normal price", days.map((day) => day.normal), colors.normal, true),
    ],
  };

  const options = {
    responsive: true,
    maintainAspectRatio: false,
    animation: reducedMotion.matches ? false : { duration: 250 },
    interaction: { mode: "index", intersect: false },
    layout: { padding: { top: 8, right: 8 } },
    scales: {
      x: {
        offset: true,
        grid: { display: false },
        border: { color: colors.axis },
        ticks: { color: colors.muted, maxRotation: 0, autoSkip: true, font: { family: mono } },
      },
      y: {
        beginAtZero: true,
        grid: { color: colors.grid },
        border: { display: false },
        ticks: {
          color: colors.muted,
          font: { family: mono },
          callback: (value) => money.format(value),
        },
      },
    },
    plugins: {
      legend: { display: false },
      tooltip: {
        backgroundColor: colors.surface,
        titleColor: colors.secondary,
        bodyColor: colors.primary,
        borderColor: colors.axis,
        borderWidth: 1,
        padding: 10,
        boxWidth: 12,
        boxHeight: 2,
        bodyFont: { family: mono },
        callbacks: {
          title(items) {
            return formatDate(days[items[0].dataIndex].date);
          },
          label(context) {
            const day = days[context.dataIndex];
            const value = money.format(context.parsed.y);
            if (context.datasetIndex === 0) {
              return ` ${value}  Lowest (${storeName(day.store)})`;
            }
            return ` ${value}  Normal`;
          },
          labelColor(context) {
            const color = context.dataset.borderColor;
            return { borderColor: color, backgroundColor: color };
          },
        },
      },
    },
  };

  if (historyState.chart) {
    historyState.chart.data = data;
    historyState.chart.options = options;
    historyState.chart.update();
  } else {
    historyState.chart = new Chart($("history-chart"), {
      type: "line",
      data,
      options,
      plugins: [crosshair],
    });
  }
}

// Redraw the chart in the new colors when the theme changes (event from site.js).
document.addEventListener("themechange", () => {
  // Wait one frame so the new CSS colors are applied before reading them.
  requestAnimationFrame(renderChart);
});
