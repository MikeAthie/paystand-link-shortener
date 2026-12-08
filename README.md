## Live demo

**[Open the live URL shortener](https://paystand-shortner-demo.pystand.workers.dev/)**

Paste an HTTP(S) destination, create a short link, open it, and return to see its click count. To try the custom-link feature, paste the same destination again and choose **Change short link**. The old address remains usable and both addresses contribute to one count. The demo is a public, shared workspace. Use a sample URL you are comfortable sharing.

**How Kort evolved.** [Empty scaffold](https://github.com/MikeAthie/paystand-link-shortener/commit/ebf4db73b040ba1fff38341840231aa9f234d4c5) → [design](https://github.com/MikeAthie/paystand-link-shortener/commit/973531ec2c9eb690947321d687980896b6e3f78e) → [HTTP and storage contract tests](https://github.com/MikeAthie/paystand-link-shortener/commit/6a6b8b621e01afd50ea1e4b851b5c8ac16f97d12) → [generated-link core](https://github.com/MikeAthie/paystand-link-shortener/commit/01d2fe01e8befaf55396d7560875a8e08dcb99a9) → [custom names and revision-guarded renames](https://github.com/MikeAthie/paystand-link-shortener/commit/c524cea5935e38156a53b6433da20105326577f7) → [live Worker and browser verification](https://github.com/MikeAthie/paystand-link-shortener/commit/eac1538a487f2f45d8d0b0bc64895f346149aeae). [PR #1](https://github.com/MikeAthie/paystand-link-shortener/pull/1) brought those stages together and preserved the individual commits.

![Kort follows a short link and refreshes its click count](docs/kort-redirect-preview.gif)

# Kort

Kort is a URL shortener built for the Paystand Senior Fullstack Engineer challenge. It creates and lists links, counts redirects, preserves links and counts across restarts, and provides a readable 404 for unknown short links. The product addition is a customizable short address that can change without breaking links already shared in documentation, announcements, or messages.

## Development timeline

All times are for December 7, 2026 in Mexico City. **Estimated start was 22:04 and the finish was 23:35.** The 1 hour 31 minute working window includes approximately 30 minutes of discovery outside Codex before the first commit at 22:34. Active time and breaks were not tracked separately. Stage ranges are approximate and overlap where testing ran alongside implementation.

| Stage | Time | Milestones |
| --- | --- | --- |
| Discovery and setup | 22:04–22:45 | Reviewed the challenge scope and initial specs. Initialized the repository at 22:34 and recorded the requirements. |
| Design and architecture | 22:45–22:56 | Agreed on the shared workspace, Python Worker and D1 architecture, custom names, and the acceptance criteria. |
| Implementation | 22:56–23:28 | Implemented the generated-link flow, committed the backend rename support at 23:07, and finished the Kort frontend and integrated release changes at 23:28. |
| Testing, QA, and deployment | 22:52–23:35 | Drafted test contracts before implementation, ran browser and D1 restart checks, set up CI, and verified the public Cloudflare demo under its final address around 23:20. Completed the final QA and documentation pass by 23:35. |

[Work log](WORK_LOG.md) · [AI development notes](AI_NOTES.md)

## Architecture

One stateless Python Worker and one D1 database serve the application. The browser and API share an origin, so the UI can call relative API paths and build short URLs from the active origin. Vite builds the React app into `frontend/dist`, which is exposed through the `ASSETS` binding. The local configuration routes requests through Python, which delegates `/` and `/assets/*` to the asset binding. The hosted demo uses an asset-routing override to serve those paths directly and routes API and public short-link requests through Python. [Local Wrangler configuration](wrangler.toml)

```mermaid
flowchart LR
    Browser["Browser"] -->|"Page and bundles"| Assets["Workers Static Assets"]
    Browser -->|"Management API or short-link GET"| Worker["Python Worker"]
    Worker -->|"Prepared SQL through DB binding"| D1[("Cloudflare D1")]
    Worker -->|"JSON, HTTP 302, or HTML error"| Browser
```

**Create or reuse.** The Worker validates the destination and computes a normalized key. An existing key returns its current link. A new key inserts the destination and its first code in a single D1 batch. The React list shows one row per stable link ID, with the original destination, current public code, and shared click count.

**Open a short link.** The Worker finds the destination through its code and increments the link counter in one `UPDATE … RETURNING` statement. A match returns HTTP 302 with a `Location` header and `Cache-Control: no-store`. An unknown code returns a readable HTML 404. The destination site handles the rest of the navigation.

**Rename.** The browser captures the current revision when the rename editor opens. The Worker appends a new code only if the stored revision still matches. The latest code becomes the one displayed in the list. All previous codes point to the same destination row.

## Tech stack

| Layer | Technology | Role |
| --- | --- | --- |
| Frontend | React 19, TypeScript, CSS | Responsive link form, availability feedback, clipboard and open actions, and click counts |
| Browser validation | Zod 4 | Checks form input and parses API responses |
| Build and assets | Vite and Workers Static Assets | Builds and serves the browser bundle |
| Backend | Python Cloudflare Workers | Routes HTTP requests, validates destinations, and handles redirects |
| Storage | Cloudflare D1 and SQL migrations | Persists destinations, code history, revisions, and counts |
| Local tooling | Node.js, npm, Python, uv, Pywrangler, and Wrangler | Installs locked dependencies and runs the local Worker with persisted D1 state |
| Verification | Jest, Playwright with Chromium, Python unittest, and SQLite | Covers browser logic, UI behavior, Worker contracts, and schema invariants |

## Design decisions

- **Use D1 as the source of truth.** Destination reuse, name ownership, and click counting all benefit from database constraints and atomic writes. `links` holds the stable ID, the first accepted URL, its unique normalized key, and its click count. `link_codes` holds every issued code and its link ID. The unique code index supports exact-case lookup. The `(link_id, seq DESC)` index supports the view that finds each link’s current code and revision. [SQL migration](migrations/0001_links.sql)
- **Normalize URL identity conservatively.** Scheme and hostname case, an explicit default port, and a missing slash can describe the same destination. For example, `HTTPS://Example.org:443` and `https://example.org/` reuse one link. Nonempty path spelling, percent escapes, query order, repeated parameters, and fragments stay distinct. The UI displays the first accepted spelling after trimming. The Worker serializes a browser-safe version for the redirect header. [Destination validation](src/destinations.py)
- **Generate compact codes and enforce names in storage.** Generated codes are eight case-sensitive Base64url characters. The generator encodes the first six bytes of SHA-256 over a fresh random nonce and the validated destination. D1 enforces uniqueness. The Worker makes at most five attempts and retries only a confirmed generated-code collision. Custom names are 3–32 lowercase letters, digits, or single hyphens between groups. `api` and `assets` are reserved. Previously issued names remain occupied. [Storage operations](src/storage.py)
- **Treat availability as advisory.** The browser debounces destination lookup and name checks independently by 350 ms and discards stale results. A locally valid submission can proceed while a check is pending. The unique code constraint decides ownership at save time. Browser validation provides immediate feedback, and Python validates again at the HTTP boundary. [Frontend API client](frontend/src/api.ts)
- **Preserve edits and shared links.** Opening the editor captures the revision, so a background refresh cannot authorize overwriting someone else’s rename. A stale save for a different code returns HTTP 409 with the latest link and keeps the local draft for review. A retry for the already-current code returns success without issuing another revision. [Rename implementation](src/storage.py)
- **Count requests through the short address.** A repeat GET counts again. HEAD, list requests, availability checks, and visits to the original URL add zero. A synchronous update keeps the count visible when the UI refreshes and makes D1 part of the redirect path. The Worker returns a readable 503 for recognized transient storage failures and avoids blindly repeating a count write after an ambiguous result. [Worker entry point](src/entry.py)

## HTTP API

Management endpoints return JSON with `Cache-Control: no-store`. A link record has `id`, `destination_url`, `code`, `clicks`, and `revision`.

| Method and path | Input | Result |
| --- | --- | --- |
| `GET /api/links` | — | HTTP 200 with `{ "links": [...] }`, newest link first |
| `POST /api/links/lookup` | `destination_url` | HTTP 200 with the current `link` or `null` |
| `GET /api/codes/availability?code=...` | Candidate custom code | HTTP 200 with `code` and `available` |
| `POST /api/links` | `destination_url` and optional `custom_code` | HTTP 201 for a new link or 200 for reuse, with `link` and `created` |
| `PATCH /api/links/{id}` | `custom_code` and `expected_revision` | HTTP 200 with the current link, 404 for an unknown ID, or 409 on conflict |
| `GET /{code}` | Current or historical code | HTTP 302 with the destination, HTML 404 for an unknown code, or HTML 503 for a recognized transient storage failure |

Send JSON bodies with `Content-Type: application/json`. Invalid fields return 422, malformed JSON returns 400, and an unsupported content type returns 415. A claimed custom name returns 409 with `error.code` set to `code_taken`. A stale rename returns 409 with `stale_revision` and the current `link`. A HEAD request to a valid short-link path returns 405 and leaves the count unchanged.

## Run locally

Use **Node.js 22.14 or later in the Node 22 series**, npm, **Python 3.13 or later**, and **uv**. Run from the repository root.

```sh
uv sync --locked
npm ci
npm run build
uv run --locked pywrangler d1 migrations apply shortener --local
uv run --locked pywrangler dev
```

Open the URL Wrangler prints, typically `http://localhost:8787`. Local D1 state defaults to `.wrangler/state`. Restart from the same directory to keep it. If you choose a different state directory, use the same `--persist-to` value for migration and each local start.

### Try the full workflow

1. In a fresh local workspace, enter a sample destination such as `https://example.org/?source=kort-demo`. Wait for lookup, set the custom name to `spring-demo`, and save.
2. Open `/spring-demo` once. Return to the workspace and confirm one click.
3. Paste the same destination, choose **Change short link**, and save `summer-demo`. Open each code once.
4. Restart the Worker with the same D1 state. Expect one row with `summer-demo` and three clicks. One more visit through `/spring-demo` brings the total to four.
5. Submit `example.org` to see invalid-URL feedback. Visit an unused path such as `/unknown-demo-code` to see the HTML 404.

## Verification

```sh
npm run typecheck
npm run test:unit
npx playwright install chromium
npm run test:frontend
uv run --locked python -m unittest discover -s tests/unit -v
uv run --locked python -m unittest discover -s tests/storage -v
```

For the HTTP suite, start a second local Worker with disposable D1 state. The tests create fixture links.

```sh
uv run --locked pywrangler d1 migrations apply shortener --local --persist-to .wrangler/http-tests
uv run --locked pywrangler dev --local --ip 127.0.0.1 --port 8794 --persist-to .wrangler/http-tests
```

Run the suite from a separate shell while the Worker is running.

```sh
PYSTAND_HTTP_ORIGIN=http://127.0.0.1:8794 uv run --locked python -m unittest discover -s tests/http -v
```

In PowerShell, set `$env:PYSTAND_HTTP_ORIGIN = 'http://127.0.0.1:8794'` and then run the same `uv run` command.

| Check | Observed result |
| --- | --- |
| Frontend build and type check | Vite built the bundle and TypeScript reported no errors. |
| Jest and Playwright | 55 Jest tests and 9 Chromium tests passed. Chromium exercised the 360 px layout, keyboard focus, and a two-tab stale rename using controlled API responses. |
| Python and SQL | 43 backend unit tests and 8 isolated SQLite tests passed. The suites cover error mapping, conflicts, rollback, shared counts, and persistence. |
| Local Worker and D1 | All 7 HTTP contract tests passed against disposable local D1. Ten concurrent redirects added ten clicks. A separate rename fixture kept its current code, ID, revision, and three clicks across a full Worker restart. One more visit through its original code raised the shared count to four. |
| Public demo | The homepage, link list, and availability endpoint returned 200. An unused short-link path returned 404. |

Earlier clean-clone verification exercised creation, a real browser redirect, and count refresh on an empty local D1 database. Six concurrent creates for the same destination returned one HTTP 201 and five HTTP 200s for the same row. D1 query plans used the unique destination and code indexes and the covering index for the latest code without an extra sort. [Implementation and QA timeline](WORK_LOG.md)

## QA and CI

Use the [QA checklist](QA.md) for the manual release smoke and the recording sequence. The integration and end-to-end suites start an isolated local Worker and D1 database and can run alongside an existing demo. Run them after building the frontend and installing Playwright Chromium.

```sh
npm run test:integration
npm run test:e2e
```

On pull requests into main and pushes to main, GitHub Actions runs frontend unit and Chromium tests, Python unit and SQL tests, live HTTP integration, and the browser acceptance tests against local D1. After both jobs pass, it publishes the frontend build and the Worker dry-run bundle with its migrations.

## Scope and limitations

- The app uses one shared workspace without sign-in, link ownership, or private lists. The demo exposes its saved destinations and lets visitors manage their current names. Separate access controls and abuse protection would be needed for a multi-user service.
- The count measures requests that go through a short code. Automated clients can count as visits, and the Worker cannot confirm whether the destination finished loading. The service provides a total count per link and stores no visitor-level analytics.
- The list currently loads every destination in one request. Historical codes remain assigned for compatibility. Pagination and a policy for retiring old codes would matter as the dataset grows.
- AI was used for design, implementation, and test development. The running app makes zero AI API calls. [AI development notes](AI_NOTES.md) · [Design specification](design.md) · [Challenge checklist](challenge-feats.md)
