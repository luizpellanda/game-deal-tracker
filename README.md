# DealWatch (game-deal-tracker)

A price tracker for PC games. Users keep a watchlist of games with the price they'd pay, and a daily collector stores each game's price at every store from the [CheapShark API](https://apidocs.cheapshark.com/) in PostgreSQL. A FastAPI backend serves the watchlist, each game's price history and a public list of the day's biggest discounts.

**Live:** https://dealwatch.dev (no sign-up needed: use the **Recruiter?** button on the home page)

I built it to practice backend development: a scheduled data pipeline, a REST API with user accounts, and a deploy of my own.

![DealWatch home page with today's biggest discounts](docs/screenshot.png)

## What it does

- **Watchlist with target prices.** Each user follows up to 10 games and sets the price they'd pay. The list shows today's lowest price, the store, a buy link and a badge when the price is below the target.
- **Price history.** Every game in a watchlist gets a chart of its lowest price per day, plus a table of all store prices.
- **Daily top deals.** The public home page shows the 10 biggest discounts of the day among well-rated games.
- **Accounts.** Sign up, log in, log out and delete the account. A shared recruiter account resets itself every day.

![A watchlist with target prices and today's lowest price](docs/watchlist.png)

## How it works

```
cron (once a day) → run.sh
   ├── seed_recruiter.py   recruiter account + its 8 games, reset every day
   ├── collector.py        prices of every watched game ──→ CheapShark (games?ids=, 25 per call)
   └── top_deals.py        today's 10 biggest discounts ──→ CheapShark (deals)
                 ↓
            PostgreSQL (users, watchlist, games, price_history, top_deals)
                 ↑
   api.py (FastAPI) ← nginx (HTTPS) ← browser (static/ pages)
```

| File | Role | Runs |
|---|---|---|
| `app.py` | Talks to CheapShark. Raises `CheapSharkError` on any failure | When called |
| `config.py` | Reads the settings from `.env` | On start |
| `auth.py` | Accounts, login with a signed token in a cookie, per-IP limits | API |
| `watchlist.py` | Add, list, change and remove watched games | API |
| `games.py` | Price history, game search and top deals | API |
| `prices.py` | Saves one price row; shared by the collector and the watchlist | When called |
| `collector.py` | Saves today's price of every watched game at every store | Once a day (cron) |
| `top_deals.py` | Replaces the list of the day's biggest discounts | Once a day (cron) |
| `seed_recruiter.py` | Creates the recruiter account and resets its watchlist | Once a day (cron) |
| `api.py` | Joins the routers and serves the web pages | Always on |
| `schema.sql` | Database tables | Once |
| `static/` | Web pages (plain HTML, CSS and JavaScript, Chart.js) | In the browser |

## API

Endpoints marked 🔒 need the login cookie and answer `401` without it.

| Endpoint | Does |
|---|---|
| `POST /auth/register` | Creates an account. `409` if the username is taken |
| `POST /auth/login` | Checks the password and sets the login cookie |
| `GET /auth/me` 🔒 | The logged-in user |
| `POST /auth/logout` | Clears the login cookie |
| `POST /auth/delete-account` 🔒 | Deletes the account after checking the password again |
| `GET /watchlist` 🔒 | The user's games with today's lowest price, store, buy link and target |
| `POST /watchlist` 🔒 | Adds a game, with an optional target price. `409` when the list is full |
| `PATCH /watchlist/{game_id}` 🔒 | Changes or clears the target price |
| `DELETE /watchlist/{game_id}` 🔒 | Removes a game from the list |
| `GET /games/search?title=` 🔒 | Searches any PC game on CheapShark. `502` if CheapShark fails |
| `GET /games/{game_id}/history` | Every store price collected for one game |
| `GET /top-deals` | The day's 10 biggest discounts |

Interactive docs at [`/docs`](https://dealwatch.dev/docs).

## Design decisions

### Each person only sees their own list

Every watchlist query filters by the logged-in user's id in the `WHERE`. Changing or removing a game that is not in your list returns `404`, the same answer as for a game that does not exist, so the API never reveals what is in someone else's list. The user id always comes from the login token, never from the request body.

### Login with a signed token in an HttpOnly cookie

Passwords are hashed with Argon2. Login returns a JWT signed with a server-only key, sent in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie, so page scripts cannot read it. An unknown username and a wrong password get the same `401` message, so the login form does not reveal which usernames exist.

### Per-IP limits on login and sign-up

Five failed logins in 15 minutes, or five new accounts in an hour, from the same IP return `429`. Behind nginx, the API reads the visitor's real IP from a header that nginx overwrites and that the API only trusts from the server itself; otherwise every visitor would share nginx's IP and one person could lock everyone out.

### Staying within CheapShark's limits

CheapShark is free, and excessive automated traffic can get a client banned permanently. The collector only fetches games that someone is watching, in batches of 25 ids per request, with at most 100 different games across all watchlists, so a full day is at most 4 requests plus 1 for the top deals. On any error it stops instead of retrying in a loop; the next attempt is the next scheduled run. Searches need a login and are cached in memory for 10 minutes.

### Idempotent daily collection

Each price is stored once per game, store and day: `UNIQUE (game_id, store_id, recorded_on)` with `ON CONFLICT DO NOTHING`. The date is computed once per run, in UTC, so running the collector twice on the same day changes nothing. A game added to a watchlist gets today's prices right away, from the same CheapShark answer that confirmed the game exists.

### Top deals that never go blank

`top_deals.py` asks for 60 deals of well-rated games (80%+ on Steam, 10,000+ reviews, over $1) and keeps the first deal of each game, since the same game appears once per store. If CheapShark fails or sends nothing, the script stops before touching the database, and the page keeps showing the previous day's list with its date.

### A demo account that cleans itself

Recruiters can log in without signing up. The recruiter account can do everything except delete itself, and every day its watchlist goes back to the same 8 games: one transaction deletes its rows and inserts the fixed list, so it is never left half reset.

### Exact money values

Prices are `NUMERIC(10,2)` in PostgreSQL and `Decimal` in Python, never floating point, so comparisons with the target price are exact to the cent.

## Tests

132 tests with pytest, against a separate database (`game_deals_test`). CheapShark is replaced by a fake in every test, so the suite never calls the real API.

```bash
createdb game_deals_test
psql -d game_deals_test -v ON_ERROR_STOP=1 -f schema.sql
pytest
```

## Setup

Developed with Python 3.14 and PostgreSQL 18.

```bash
git clone https://github.com/luizpellanda/game-deal-tracker.git
cd game-deal-tracker
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create the database and its tables:

```bash
createdb game_deals
psql -d game_deals -v ON_ERROR_STOP=1 -f schema.sql
```

Create a `.env` file in the project folder:

```
DATABASE_URL=postgresql:///game_deals
SECRET_KEY=<64 random hex characters, e.g. from: python3 -c "import secrets; print(secrets.token_hex(32))">
RECRUITER_PASSWORD=recruiter
```

Create the recruiter account, collect today's prices and top deals, then start the server and open http://127.0.0.1:8000:

```bash
python seed_recruiter.py
python collector.py
python top_deals.py
uvicorn api:app --reload
```

The login cookie is `Secure`, so outside `localhost` the site needs HTTPS. In production, cron runs `run.sh` once a day.

## Status

- [x] Phase 1: daily, idempotent price collector, REST API and a web page with price charts
- [x] Phase 2: user accounts, watchlists with target prices, daily top deals, deploy with HTTPS
- [ ] Phase 3: Discord alert when a game drops below the target price

## Stack

Python 3, FastAPI, PostgreSQL (psycopg 3), pwdlib (Argon2), PyJWT, requests, pytest, Chart.js. Deployed on a DigitalOcean droplet with systemd, nginx, Let's Encrypt and cron.

## Credits

Prices from the [CheapShark API](https://apidocs.cheapshark.com/). Prices in USD. Store links go through CheapShark.
