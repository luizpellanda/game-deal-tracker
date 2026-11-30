// Landing page. It only talks to our own API:
//   GET /games, GET /games/{id}/history (through history.js), POST /auth/login (recruiter button)
// Helpers ($, el, money, coverImage, showHistory...) come from history.js, loaded first.
// URLs are relative, so the page also works when served under a path like /deals/.

const TOP_COUNT = 10;
const AFTER_LOGIN = "watchlist.html";

const state = {
  games: [],
};

// ---------------------------------------------------------------------------
// Deal cards
// ---------------------------------------------------------------------------

function byDiscountThenTitle(a, b) {
  const da = a.discount_percent ?? -1;
  const db = b.discount_percent ?? -1;
  return db - da || a.title.localeCompare(b.title);
}

function dealCard(game) {
  const card = el("button", "deal-card");
  card.type = "button";
  card.dataset.historyId = String(game.id);
  card.setAttribute("aria-pressed", "false");

  const cover = el("div", "deal-cover");
  cover.append(coverImage(game.thumb_url));

  if (game.discount_percent > 0) {
    const off = el("span", "deal-off", `−${game.discount_percent}%`);
    off.setAttribute("aria-label", `${game.discount_percent} percent off`);
    cover.append(off);
  } else if (game.lowest_price !== null) {
    cover.append(el("span", "deal-off none", "Full price"));
  }

  const body = el("div", "deal-body");
  body.append(el("span", "deal-title", game.title));
  const prices = el("div", "deal-prices");
  if (game.lowest_price === null) {
    prices.append(el("span", "price-none", "No price yet"));
  } else {
    prices.append(el("span", "price-now", money.format(game.lowest_price)));
    if (game.discount_percent > 0) {
      const was = el("span", "price-was", money.format(game.normal_price));
      was.setAttribute("aria-label", `normally ${money.format(game.normal_price)}`);
      prices.append(was);
    }
  }
  body.append(prices);

  card.append(cover, body);
  card.addEventListener("click", () => showHistory(game));
  return card;
}

function showSkeleton() {
  const grid = $("deal-grid");
  grid.replaceChildren();
  for (let i = 0; i < 4; i += 1) {
    const item = el("li", "deal-card skeleton");
    item.setAttribute("aria-hidden", "true");
    const body = el("div", "deal-body");
    const long = el("span", "bar");
    long.style.width = "70%";
    const short = el("span", "bar");
    short.style.width = "35%";
    body.append(long, short);
    item.append(el("div", "deal-cover"), body);
    grid.append(item);
  }
}

async function loadDeals() {
  const grid = $("deal-grid");
  showSkeleton();
  try {
    const games = await getJson("games");
    state.games = games
      .filter((game) => game.lowest_price !== null)
      .sort(byDiscountThenTitle)
      .slice(0, TOP_COUNT);

    grid.replaceChildren();
    if (state.games.length === 0) {
      setStatus($("deals-status"), "No prices collected yet. They appear after the first daily collection.");
      return;
    }

    for (const game of state.games) {
      const item = el("li");
      item.append(dealCard(game));
      grid.append(item);
    }

    // The biggest discount also gets the big card in the hero.
    const best = state.games[0];
    const hero = $("hero-deal");
    hero.replaceChildren(dealCard(best), el("p", "hero-caption", "Biggest discount today"));
  } catch {
    grid.replaceChildren();
    setStatus($("deals-status"), "Could not load today's deals. Please try again in a minute.", true);
  } finally {
    grid.setAttribute("aria-busy", "false");
  }
}

// ---------------------------------------------------------------------------
// "Recruiter?" balloon
// ---------------------------------------------------------------------------

function setUpRecruiter() {
  const toggle = $("recruiter-toggle");
  const balloon = $("recruiter-balloon");
  const loginButton = $("recruiter-login");

  function setOpen(open) {
    balloon.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
  }

  toggle.addEventListener("click", () => setOpen(balloon.hidden));

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !balloon.hidden) {
      setOpen(false);
      toggle.focus();
    }
  });

  document.addEventListener("click", (event) => {
    if (!balloon.hidden && !balloon.contains(event.target) && event.target !== toggle) {
      setOpen(false);
    }
  });

  loginButton.addEventListener("click", async () => {
    loginButton.disabled = true;
    loginButton.textContent = "Logging in…";
    setStatus($("recruiter-error"), "");
    try {
      const response = await fetch("auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: "recruiter", password: "recruiter" }),
      });
      if (response.ok) {
        window.location.href = AFTER_LOGIN;
        return;
      }
      const message = response.status === 429
        ? "Too many login attempts. Try again later."
        : "The recruiter account isn't available right now. Please try again later.";
      setStatus($("recruiter-error"), message, true);
    } catch {
      setStatus($("recruiter-error"), "Can't reach the server. Check your connection and try again.", true);
    }
    loginButton.disabled = false;
    loginButton.textContent = "Log in as recruiter";
  });
}

setUpRecruiter();
loadDeals();
