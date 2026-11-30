# Turbo Ticketing Tornado

Ticketing for the RB Salzburg stadium (32,000 seats): single-match and season tickets through several sales
channels, plus the entry check at the turnstile. Business rules and architecture: see `../AGENTS.md` and
`../docs/` (glossary, ADRs 0001–0008, implementation plan in `../docs/HANDOFF.md`).

## Setup

Python 3.14, [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just). All commands run in this folder.

```
uv sync
just migrate
just seed          # stadium, teams, matches, prices and test accounts (idempotent)
just runserver
```

Create `.env` from `.env.example` and set `TEST_ACCOUNT_PASSWORD` (the value is in your local `.env`, never committed).
Test accounts created by the seed (password = `TEST_ACCOUNT_PASSWORD`): `alice` (regular), `bob` (reduced price),
`fan` (fan club member, may buy the fan sector), `clerk` (Box Office Clerk).

## Entry points

| URL | What |
|---|---|
| `/shop/` | web sales, customer login, card payment |
| `/app/`, `/kiosk/` | the same flow for the app and kiosk channels |
| `/box-office/` | Box Office Clerk login, cash or card, anonymous or named buyers |
| `/access/` | turnstile simulator, calls `POST /api/access/check` |
| `/admin/venue/match/` | set the match status (ACTIVE, CONDUCTED, CANCELLED) with actions; staff login |
| `/accounts/login/`, `/accounts/signup/` | login and registration (registration creates a regular customer) |

## Management commands

```
just seed                                   # seed_stadium
uv run python manage.py set_match_status <match_id> ACTIVE|CONDUCTED|CANCELLED
uv run python manage.py set_customer <username> --type FAN_CLUB_MEMBER --staff
```

## Tests

```
just test            # SQLite: the row-lock tests are skipped, the rest runs
just test-mariadb    # MariaDB in containers (needs docker): the concurrency proof of ADR 0003
```

## Containers

```
just compose         # MariaDB, gunicorn and nginx on http://localhost:8000
```

On every start the app container runs `migrate`, `seed_stadium` (including the test accounts) and creates the
admin user. No dump is needed, the data is always built from the migrations. `TEST_ACCOUNT_PASSWORD` must be set in
`.env`, `just` passes it to compose.

Local logins on `http://localhost:8000`:
- Admin (`/admin/`, `/accounts/login/`): `admin` / value of `DJANGO_SUPERUSER_PASSWORD` in `.env` (`admin`)
- Test accounts (`alice`, `bob`, `fan`, `clerk`): password = `TEST_ACCOUNT_PASSWORD` from `.env`
- Box Office: `clerk` at `/box-office/`

## Layout

- `core/` the seams: protocols (`interfaces.py`) and records, enumerations, errors (`domain.py`)
- `venue/` stadium master data and match status; `ticketing/` tickets, holds, checkout, sales views; `access/` entry check
- `customers/` the customer (user) model with the Account Status and the staff flag
- `swd_django_demo/` settings, URLs, the DI container (composition root) and shared test fixtures
