// Landing page. It only talks to our own API:
//   GET /top-deals, POST /auth/login (recruiter button)
// Helpers ($, el, money, coverImage, storeName, formatDate...) come from history.js, loaded first.
// URLs are relative, so the page also works when served under a path like /deals/.

const AFTER_LOGIN = "watchlist.html";
// Store links must go through CheapShark (their rule), never straight to the store.
const BUY_URL = "https://www.cheapshark.com/redirect?dealID=";

// ---------------------------------------------------------------------------
// Deal cards (top deals saved once a day by top_deals.py)
// ---------------------------------------------------------------------------

function todayUtc() {
  return new Date().toISOString().slice(0, 10);
}

// The whole card is the buy link (new tab). Without a dealID it is a plain card.
function dealCard(deal) {
  const store = storeName(deal.store_id);
  let card;
  if (deal.deal_id) {
    card = el("a", "deal-card");
    // dealID comes already URL-encoded from CheapShark: decode first so it is not encoded twice.
    card.href = BUY_URL + encodeURIComponent(decodeURIComponent(deal.deal_id));
    card.target = "_blank";
    card.rel = "noopener";
    card.setAttribute("aria-label", `${deal.title}, ${money.format(deal.sale_price)} at ${store}. Opens the store in a new tab.`);
  } else {
    card = el("div", "deal-card static");
  }

  const discount = Math.round(deal.savings);
  const cover = el("div", "deal-cover");
  cover.append(coverImage(deal.thumb_url));
  const off = el("span", "deal-off", `−${discount}%`);
  off.setAttribute("aria-label", `${discount} percent off`);
  cover.append(off);

  const body = el("div", "deal-body");
  body.append(el("span", "deal-title", deal.title));

  const prices = el("div", "deal-prices");
  prices.append(el("span", "price-now", money.format(deal.sale_price)));
  const was = el("span", "price-was", money.format(deal.normal_price));
  was.setAttribute("aria-label", `normally ${money.format(deal.normal_price)}`);
  prices.append(was);
  body.append(prices);

  const storeLine = el("span", "deal-store", `at ${store}`);
  if (deal.deal_id) {
    storeLine.append(" · ", el("span", "buy-link", "Buy"));
  }
  body.append(storeLine);

  card.append(cover, body);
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

// Says which day the list is from. If today's update has not run (or failed),
// the list is yesterday's, and the page says so instead of pretending.
function showListDate(recordedOn) {
  const dateLine = $("deals-date");
  if (recordedOn === todayUtc()) {
    dateLine.textContent = `Updated ${formatDate(recordedOn)}`;
  } else {
    dateLine.textContent = `List from ${formatDate(recordedOn)}. Today's update isn't in yet.`;
  }
}

async function loadDeals() {
  const grid = $("deal-grid");
  showSkeleton();
  try {
    const deals = await getJson("top-deals");

    grid.replaceChildren();
    if (deals.length === 0) {
      setStatus($("deals-status"), "Today's deals aren't in yet. They show up after the daily update.");
      return;
    }

    showListDate(deals[0].recorded_on);
    for (const deal of deals) {
      const item = el("li");
      item.append(dealCard(deal));
      grid.append(item);
    }

    // The biggest discount (position 1) also gets the big card in the hero.
    const hero = $("hero-deal");
    hero.replaceChildren(dealCard(deals[0]), el("p", "hero-caption", "Biggest discount of the day"));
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
