# Pystand

The repository was initialized on December 7, 2026 at 22:34 Mexico City time. Core implementation began at about 22:56. The final working-time log will include earlier planning, active time, and any substantial breaks.

Pystand shortens HTTP(S) URLs with a Python Cloudflare Worker, local D1, and a React interface. The current milestone covers generated links. Custom names, availability, and renaming are the next milestone. [Design](design.md)

## Run locally

Use Node.js 22.14 or later in the Node 22 series, npm, uv, and Python 3.13 or later for the development CLI. From the repository root:

```sh
uv sync --locked
npm ci
npm run build
uv run --locked pywrangler d1 migrations apply shortener --local
uv run --locked pywrangler dev
```

Open the local URL printed by Wrangler, typically `http://localhost:8787`. Paste a destination, create a short link, and open the short address itself. On return, the list shows the updated count. To check persistence, stop and restart the same command from the same directory. If you use `--persist-to`, pass the same directory when applying migrations and on each run.

## Core verification

- Ran the documented setup from a fresh local clone. The Worker served the UI, created a link on an empty D1 database, and listed one click after its redirect.

- Built and type-checked the frontend. A real Chromium session at 360 px created a link, followed it to a local HTTP destination, and saw the count update. It also exercised clipboard copy, the new-tab action, invalid input, and a readable 404.
- Exercised the real local Worker and D1. Six concurrent create requests for one destination returned one 201 and five 200s for the same row. Ten concurrent redirects added ten clicks. HEAD added zero. Equivalent URLs reused the first saved spelling, while different fragments separated the links.
- Stopped the Worker, confirmed its port was closed, and restarted against the same local D1 directory. Two previously created links kept their codes, destinations, and counts of one and ten.
- Ran the storage suite against the checked-in migration using SQLite. Those results cover schema behavior. Browser and HTTP checks exercised the local Worker separately.

To rerun the storage checks:

```sh
npm run typecheck
uv run --locked python -m unittest discover -s tests/storage -v
```

The HTTP tests use a disposable local database because they create fixture links. The full contract suites include the custom-name milestone.

The verified core checkout reported zero findings from `npm audit --omit=dev`. The full audit reported 18 moderate findings in test tooling.

## CI and delivery

GitHub Actions runs the frontend and Worker checks on pull requests into main and on pushes to main. The frontend job type-checks and builds the app, runs core client tests, and exercises the core flow in Chromium. The backend job runs the storage suite and starts a disposable local D1 Worker twice to check creation, validation, concurrent redirects, and persistence.

After both jobs pass, the workflow publishes frontend and Worker bundle artifacts to the run. The Worker bundle includes its D1 migrations. Packaging uses Wrangler's dry run and needs no Cloudflare account or credentials. The full contract suites include custom links, which are outside this core milestone.

Run the same core checks locally after installing dependencies and building the frontend:

```sh
npm run typecheck
npm run test:unit:core
npm run test:frontend:core
uv run --locked python -m unittest discover -s tests/storage -v
uv run --locked python tests/http/check_core.py
```
