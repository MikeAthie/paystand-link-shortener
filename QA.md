# Paystand QA and demo checklist

Run from the repository root. Install the locked dependencies and Chromium, then build the frontend.

```sh
uv sync --locked
npm ci
npx playwright install chromium
npm run build
npm run test:integration
npm run test:e2e
```

Both acceptance commands start a Worker with a temporary local D1 database. The integration suite runs the HTTP contracts and checks that a renamed link retains three clicks after restart. The browser suite uses the real frontend and Worker for redirects, click updates, error feedback, and a two-tab rename conflict.

## Manual release smoke

Use a disposable local state directory and an available port for a fresh demo.

```sh
uv run --locked pywrangler d1 migrations apply shortener --local --persist-to .wrangler/qa
uv run --locked pywrangler dev --port 8793 --persist-to .wrangler/qa
```

| Action | Expected result |
| --- | --- |
| Create a link with the custom field blank | An eight-character code appears in one row at zero clicks. |
| Open the short URL and return | The destination loads and the row shows one click. |
| Submit an invalid URL | The form explains that the destination needs an HTTP(S) URL. |
| Open an unknown short code | The browser shows a readable page with HTTP 404. |
| Paste the original destination and rename its link | The existing row changes its name. The saved original short URL still redirects. Open the old and new URLs once each and check for three total clicks. |
| Restart with the same persistence directory | The row preserves the new name and three clicks. |
| Rename from two tabs | The first write wins. The stale editor keeps its draft, shows the latest name, and asks for review. |

## Record the 1–3 minute product demo

Use a fresh workspace and a destination that loads quickly. In one take, create a link, follow it, return to show the changed count, submit invalid input, visit an unknown code, then rename the same link as the custom feature. Keep the address bar and feedback visible. Keep restart and two-tab checks in the QA evidence. Narration is optional.
