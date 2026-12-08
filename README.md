# Kort

The repository was initialized on December 7, 2026 at 22:34 Mexico City time. Core implementation began at about 22:56. The earlier discovery and design session took an estimated 30–45 active minutes. See the [work log](WORK_LOG.md) for the estimate, scope, and implementation milestones.

Kort shortens HTTP(S) URLs with a Python Cloudflare Worker, local D1, and a React interface. [Design](design.md)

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
- In a fresh local Worker and D1 smoke run, created a link with generated code `3FJkO6ZV` and followed it once. Renamed it to `summer-demo` and followed both codes. All three visits returned HTTP 302 and reached the destination. After restarting the Worker with the same D1 state, `GET /api/links` still showed one link with current code `summer-demo` and exactly three clicks. The link ID and revision matched the pre-restart response.
- All seven HTTP contract tests passed against a disposable local Worker and D1 database. The `spring-demo` to `summer-demo` fixture held at three clicks after a HEAD request and after restart. The next GET through `spring-demo` raised the count to four.
- Local D1 query plans used the unique destination and code indexes. The latest-code query used the covering `(link_id, seq DESC)` index without a temporary sort.
- Ran the storage suite against the checked-in migration using SQLite. Those results cover schema behavior. Browser and HTTP checks exercised the local Worker separately.

To rerun the storage checks:

```sh
npm run typecheck
uv run --locked python -m unittest discover -s tests/storage -v
```

The HTTP tests use a disposable local database because they create fixture links. The full contract suites include the custom-name milestone.

The verified core checkout reported zero findings from `npm audit --omit=dev`. The full audit reported 18 moderate findings in test tooling.

## QA and CI

Use the [QA checklist](QA.md) for the manual release smoke and the recording sequence. The integration and end-to-end suites start an isolated local Worker and D1 database and can run alongside an existing demo. Run them after building the frontend and installing Playwright Chromium.

```sh
npm run test:integration
npm run test:e2e
```

On pull requests into main and pushes to main, GitHub Actions runs frontend unit and Chromium tests, Python unit and SQL tests, live HTTP integration, and the browser acceptance tests against local D1. After both jobs pass, it publishes the frontend build and the Worker dry-run bundle with its migrations.
