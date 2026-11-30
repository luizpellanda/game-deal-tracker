// Watchlist page (logged in only). It talks to our own API:
//   GET /auth/me, GET /watchlist, POST /watchlist, PATCH /watchlist/{id}, DELETE /watchlist/{id},
//   GET /games/search, GET /games/{id}/history (through history.js)
// Helpers ($, el, money, coverImage, showHistory...) come from history.js, loaded first.

const WATCHLIST_MAX_GAMES = 10; // same limit as the API
const SEARCH_COOLDOWN_MS = 2000; // one search every 2 seconds, to keep CheapShark calls low

const state = {
  items: [],
  lastSearchAt: 0,
};

// ---------------------------------------------------------------------------
// API
// ---------------------------------------------------------------------------

// Send a request with an optional JSON body. Never throws.
// Returns { ok, status, detail, data }. A 401 means the login expired: go to the log in page.
async function api(method, url, body) {
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, detail: "", data: null };
  }

  if (response.status === 401) {
    window.location.replace("login.html");
    return { ok: false, status: 401, detail: "", data: null };
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    // Empty or non-JSON body.
  }
  // FastAPI sends a list of problems on 422 and a plain text otherwise.
  const detail = data && typeof data.detail === "string" ? data.detail : "";
  return { ok: response.ok, status: response.status, detail, data };
}

function friendlyError(result) {
  if (result.status === 0) {
    return "Can't reach the server. Check your connection and try again.";
  }
  if (result.status >= 500 && result.status !== 502) {
    return "Something went wrong on our side. Please try again in a minute.";
  }
  return result.detail || "Something went wrong. Please try again.";
}

// ---------------------------------------------------------------------------
// Target price
// ---------------------------------------------------------------------------

const TARGET_RULE = "Use a price from $0.01 to $1,000, with up to 2 decimals.";

// "" -> null (no target). "19.9" -> "19.90". Bad input -> undefined.
function parseTarget(text) {
  const value = text.trim().replace(/^\$/, "");
  if (value === "") {
    return null;
  }
  if (!/^\d+(\.\d{1,2})?$/.test(value)) {
    return undefined;
  }
  const number = Number(value);
  if (number <= 0 || number > 1000) {
    return undefined;
  }
  return number.toFixed(2);
}

function targetInput(id, value) {
  const input = el("input", "input input-small");
  input.id = id;
  input.type = "text";
  input.inputMode = "decimal";
  input.autocomplete = "off";
  input.placeholder = "No target";
  input.maxLength = 8;
  input.value = value === null || value === undefined ? "" : Number(value).toFixed(2);
  return input;
}

// ---------------------------------------------------------------------------
// The list
// ---------------------------------------------------------------------------

function updateCount() {
  const count = state.items.length;
  $("list-count").textContent = `${count} of ${WATCHLIST_MAX_GAMES} games`;
  $("list-empty").hidden = count > 0;
}

function watchCard(item) {
  const card = el("li", "watch-card");

  // Cover: opens the price history.
  const open = el("button", "watch-open");
  open.type = "button";
  open.dataset.historyId = String(item.game_id);
  open.setAttribute("aria-pressed", "false");
  open.setAttribute("aria-label", `Price history of ${item.title}`);

  const cover = el("div", "deal-cover");
  cover.append(coverImage(item.thumb_url));
  if (item.discount_percent > 0) {
    const off = el("span", "deal-off", `−${item.discount_percent}%`);
    off.setAttribute("aria-label", `${item.discount_percent} percent off`);
    cover.append(off);
  } else if (item.lowest_price !== null) {
    cover.append(el("span", "deal-off none", "Full price"));
  }
  if (item.below_target) {
    cover.append(el("span", "target-badge", "Below your target!"));
  }
  open.append(cover);
  open.addEventListener("click", () => showHistory({
    id: item.game_id,
    title: item.title,
    discount_percent: item.discount_percent,
  }));

  // Title and today's price.
  const body = el("div", "watch-body");
  body.append(el("h3", "deal-title", item.title));

  const prices = el("div", "deal-prices");
  if (item.lowest_price === null) {
    prices.append(el("span", "price-none", "No price yet"));
  } else {
    prices.append(el("span", "price-now", money.format(item.lowest_price)));
    if (item.discount_percent > 0) {
      const was = el("span", "price-was", money.format(item.normal_price));
      was.setAttribute("aria-label", `normally ${money.format(item.normal_price)}`);
      prices.append(was);
    }
  }
  body.append(prices);
  if (item.lowest_price !== null) {
    const store = el("p", "watch-store", `Lowest today at ${storeName(item.store_id)}`);
    if (item.deal_id) {
      // CheapShark rules: store links must go through CheapShark's own redirect.
      const buy = el("a", "buy-link", "Buy");
      buy.href = `https://www.cheapshark.com/redirect?dealID=${encodeURIComponent(decodeURIComponent(item.deal_id))}`;
      buy.target = "_blank";
      buy.rel = "noopener";
      buy.setAttribute("aria-label", `Buy ${item.title} at ${storeName(item.store_id)} (opens CheapShark in a new tab)`);
      store.append(" · ", buy);
    }
    body.append(store);
  }

  // Change the target, or clear it (empty = only follow the price).
  const form = el("form", "target-form");
  form.noValidate = true;
  const inputId = `target-${item.game_id}`;
  const label = el("label", "target-label", "Your target");
  label.htmlFor = inputId;
  const input = targetInput(inputId, item.target_price);
  const save = el("button", "button button-secondary button-small", "Save");
  save.type = "submit";
  const row = el("div", "target-row");
  row.append(input, save);
  const message = el("p", "mini-status");
  message.setAttribute("role", "status");
  form.append(label, row, message);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const target = parseTarget(input.value);
    if (target === undefined) {
      setStatus(message, TARGET_RULE, true);
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return;
    }
    input.removeAttribute("aria-invalid");
    save.disabled = true;
    setStatus(message, "Saving…");
    const result = await api("PATCH", `watchlist/${item.game_id}`, { target_price: target });
    save.disabled = false;
    if (!result.ok) {
      setStatus(message, result.status === 422 ? TARGET_RULE : friendlyError(result), true);
      return;
    }
    await loadList();
  });

  // Remove: two clicks, so a slip does not lose the game.
  const remove = el("button", "text-button text-danger", "Remove from list");
  remove.type = "button";
  let confirmTimer;
  remove.addEventListener("click", async () => {
    if (remove.dataset.confirm !== "yes") {
      remove.dataset.confirm = "yes";
      remove.textContent = "Click again to remove";
      clearTimeout(confirmTimer);
      confirmTimer = setTimeout(() => {
        remove.dataset.confirm = "";
        remove.textContent = "Remove from list";
      }, 4000);
      return;
    }
    clearTimeout(confirmTimer);
    remove.disabled = true;
    remove.textContent = "Removing…";
    const result = await api("DELETE", `watchlist/${item.game_id}`);
    if (!result.ok && result.status !== 404) {
      remove.disabled = false;
      remove.dataset.confirm = "";
      remove.textContent = "Remove from list";
      setStatus(message, friendlyError(result), true);
      return;
    }
    if (historyState.selectedId === item.game_id) {
      hideHistory();
    }
    await loadList();
  });

  body.append(form, remove);
  card.append(open, body);
  return card;
}

async function loadList() {
  const result = await api("GET", "watchlist");
  if (!result.ok) {
    setStatus($("list-status"), "Could not load your watchlist. Please try again in a minute.", true);
    return;
  }
  setStatus($("list-status"), "");
  state.items = result.data;

  const grid = $("watch-grid");
  grid.replaceChildren(...state.items.map(watchCard));
  markSelectedGame();
  updateCount();
  renderResultButtons();
}

// ---------------------------------------------------------------------------
// Search and add
// ---------------------------------------------------------------------------

function inList(gameId) {
  return state.items.some((item) => item.game_id === gameId);
}

function resultRow(game) {
  const row = el("li", "result");
  row.dataset.gameId = String(game.id);

  const thumb = el("img", "result-thumb");
  thumb.alt = "";
  thumb.loading = "lazy";
  thumb.width = 120;
  thumb.height = 45;
  if (game.thumb_url) {
    thumb.src = game.thumb_url;
  }
  thumb.addEventListener("error", () => thumb.classList.add("broken"));

  const info = el("div", "result-info");
  info.append(el("span", "result-title", game.title));
  info.append(el("span", "result-price", `From ${money.format(game.cheapest_price)}`));

  const form = el("form", "result-form");
  form.noValidate = true;
  const inputId = `add-target-${game.id}`;
  const label = el("label", "visually-hidden", `Target price for ${game.title} (optional)`);
  label.htmlFor = inputId;
  const input = targetInput(inputId, null);
  input.placeholder = "Target $";
  const add = el("button", "button button-small", "Add");
  add.type = "submit";
  form.append(label, input, add);

  const message = el("p", "mini-status");
  message.setAttribute("role", "status");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const target = parseTarget(input.value);
    if (target === undefined) {
      setStatus(message, TARGET_RULE, true);
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return;
    }
    input.removeAttribute("aria-invalid");
    add.disabled = true;
    add.textContent = "Adding…";
    setStatus(message, "");
    const result = await api("POST", "watchlist", { game_id: game.id, target_price: target });
    if (!result.ok) {
      add.disabled = false;
      add.textContent = "Add";
      setStatus(message, result.status === 422 ? TARGET_RULE : friendlyError(result), true);
      return;
    }
    await loadList();
    setStatus(message, "Added to your list.");
  });

  row.append(thumb, info, form, message);
  return row;
}

// After the list changes, show "In your list" on results that are already there.
function renderResultButtons() {
  for (const row of document.querySelectorAll(".result")) {
    const gameId = Number(row.dataset.gameId);
    const form = row.querySelector(".result-form");
    let done = row.querySelector(".result-done");
    if (inList(gameId)) {
      form.hidden = true;
      if (!done) {
        done = el("span", "result-done", "In your list");
        row.insertBefore(done, form);
      }
    } else {
      form.hidden = false;
      if (done) {
        done.remove();
      }
    }
  }
}

function setUpSearch() {
  const form = $("search-form");
  const input = $("search-input");
  const button = form.querySelector("button");
  const status = $("search-status");
  const results = $("search-results");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const title = input.value.trim();
    if (title.length < 2) {
      setStatus(status, "Type at least 2 letters.", true);
      input.focus();
      return;
    }
    const wait = state.lastSearchAt + SEARCH_COOLDOWN_MS - Date.now();
    if (wait > 0) {
      setStatus(status, "One search every 2 seconds, please.", true);
      return;
    }
    state.lastSearchAt = Date.now();

    button.disabled = true;
    setStatus(status, "Searching…");
    const result = await api("GET", `games/search?title=${encodeURIComponent(title)}`);
    button.disabled = false;

    if (!result.ok) {
      results.replaceChildren();
      const message = result.status === 502
        ? "Could not reach CheapShark. Try again later."
        : friendlyError(result);
      setStatus(status, message, true);
      return;
    }
    if (result.data.length === 0) {
      results.replaceChildren();
      setStatus(status, `No PC games found for "${title}".`);
      return;
    }
    setStatus(status, "");
    results.replaceChildren(...result.data.map(resultRow));
    renderResultButtons();
  });
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------

async function start() {
  const me = await api("GET", "auth/me");
  if (!me.ok) {
    if (me.status !== 401) {
      setStatus($("page-loading"), friendlyError(me), true);
    }
    return; // 401: api() is already sending the person to the log in page.
  }

  $("recruiter-note").hidden = me.data.username !== "recruiter";
  setUpSearch();
  await loadList();
  $("page-loading").hidden = true;
  $("page-content").hidden = false;
}

start();
