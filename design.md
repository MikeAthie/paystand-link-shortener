# Paystand link shortener design

Paystand's brief sets the assessment scope. The app runs locally and makes zero AI calls. Custom short links are the one addition. A rename changes the displayed name while previous short links continue to redirect and share the same counter. [Challenge checklist](challenge-feats.md)

## Agreed architecture

- Use one trusted local workspace and list every saved destination. Access to that workspace includes the ability to rename its links. The product collects no client IP addresses.
- One stateless Python Cloudflare Worker serves the Vite build and the API on the same origin. The Worker handles unknown short codes with a readable HTTP 404. One local D1 database stores links, codes, and counts. [Workers static asset routing](https://developers.cloudflare.com/workers/static-assets/binding/)
- Generate eight random Base64url characters. The normalized destination key determines whether a link already exists. D1 enforces unique codes, and a confirmed generated-code collision allows a bounded retry.
- Name availability is advisory. A locally valid draft can be saved while the check is pending or after it reports available, taken, or unknown. The Worker and D1 decide the result of the write.
- Store the original destination and shared count under a stable link ID. Each issued code points to that ID. Create the destination and its first code together, guard rename writes with the captured revision, and increment the shared count atomically before returning a temporary, uncached redirect. [D1 transactions](https://developers.cloudflare.com/d1/worker-api/d1-database/#batch) · [Atomic D1 updates](https://developers.cloudflare.com/d1/best-practices/query-d1/#conditional-atomic-updates-update--where--returning)

## Frontend

### Layout and visual direction

Use React, TypeScript, and Zod 4 at `/`. Give the workspace one form and a **Your links** section. Keep **Last opened** in the backlog.

Use a white canvas (`#FFFFFF`), ink text (`#171717`), secondary text (`#555555`), and a black primary button with white text. Use local sans-serif type, left-aligned labels, tabular click counts, visible control borders, underlined links, simple dividers, and an 8 px spacing rhythm. The reference suggests a muted green for the origin prefix and positive status. The sketch uses the specified white canvas and black button. In implementation, use the Scandinavian design skill's Apply mode and review the rendered desktop and phone layouts when the skill is available. [Scandinavian design skill](https://github.com/ericzakariasson/scandinavian-design/blob/main/skills/scandinavian-design/SKILL.md)

Illustrative layout after lookup confirms a new destination. The form stays narrower than the desktop list. The origin prefix uses the running app's origin and slash.

```text
Desktop
Shorten a link
Destination URL
[ https://docs.python.org/3/library/asyncio.html                 ]
Custom short link (optional)
[ <origin>/ | asyncio                     ] [ Create short link ]
Available

Your links                                     Clicks     Actions
/docs                                             12     Copy  Open ↗
https://docs.python.org/3/library/asyncio.html
──────────────────────────────────────────────────────────────────

360 px
Shorten a link
Destination URL
[ https://docs.python.org/…   ]
Custom short link (optional)
[ <origin>/ | asyncio         ]
Available
[ Create short link           ]

Your links
/docs
https://docs.python.org/3/
library/asyncio.html
12 clicks          Copy  Open ↗
───────────────────────────────
```

### Form states and access

| State | Behavior |
| --- | --- |
| Empty or invalid | Start with the visible **Destination URL** label, a URL example, and **Create short link**. Show syntax errors on blur or submit and focus the first invalid field after a failed submit. |
| New destination | After a successful lookup, show **Custom short link (optional)**. The fixed origin prefix sits outside the editable name. Leaving the name blank generates a code. |
| Existing destination | Show **This destination already has a short link**, the current code, and **Change short link**. The button opens the inline editor without sending a write. |
| Checking a name | Show **Checking availability…**, **Available**, **That name is already in use. Try another**, or **Availability unknown**. Current and historical names are taken. Show **Current name** when a rename draft matches the current custom code and disable saving that no-op. |
| Creating or saving | Submit once while a write is pending. Keep submitted values on failure and announce success only on a confirmed result. A create response for an existing destination shows its current link and the explicit rename action. If the write result is unknown, look up what was saved before offering another write. |
| Inline rename | Show the existing short address, **New short link**, **Save changes**, and **Cancel**. A generated code outside the custom name format starts with an empty name field. Explain that the old link still works and both share the count. Capture the revision when the editor opens. |
| Name or revision conflict | Keep the draft and place a claimed-name error beside the field. For a stale revision, show the latest code and require explicit review before another save. A background refresh cannot silently recapture the revision. |

Keyboard order follows the visible form, then the list. Opening rename focuses the new name. Cancel or Escape returns focus to **Change short link**. After a successful rename, focus the updated link or **Change short link**. Associate hints and errors with their inputs and announce current availability, results, and copy feedback in a polite live region. A background check leaves focus where it is.

### Data and request boundaries

- The form owns input values, request status, and the rename draft. The list owns server-confirmed rows by stable link ID. Sort by descending ID, keep one row per link, and keep the row in place on rename. Show distinct loading, empty, populated, and error states. Keep rows visible during refresh.
- Use Zod to accept trimmed, absolute HTTP(S) URLs, including localhost. Check the raw spelling for an explicit scheme and double slash, a hostname, valid port syntax, and disallowed characters or user-info. Submit the original validated spelling with its path, query, and fragment. A custom name is 3–32 lowercase letters, numbers, and single hyphens between groups. Reserve `api` and `assets`. Omit a blank `custom_code` for creation. The Worker validates independently. [Zod URL validation](https://zod.dev/api#urls)
- Use independent 350 ms debounces for destination lookup and name availability. Clear the affected result as soon as an input changes, cancel pending reads, and ignore stale completions. Apply write results to the row they affect and keep a late result for one destination from overwriting the form for another. Keep older list reads from overwriting a confirmed rename.
- Use `POST /api/links/lookup`, `GET /api/codes/availability`, `GET /api/links`, `POST /api/links`, and `PATCH /api/links/{id}`. A link has a stable ID, destination URL, current code, click count, and revision. Create returns 201 for a new link or 200 for reuse. A name or revision conflict is 409. The Worker handles public redirects and their 404 and 503 responses.
- Build the short address from the current origin and returned code. Copy that address. Open it with a normal link and label the separate new-tab action. Counted URLs stay out of prefetch. Refresh the list on return to the tab or restoration from browser history.

### Submit during destination lookup

Enter or **Create short link** submits a locally valid URL immediately, including while lookup is pending. Until lookup confirms a fresh destination, keep the optional custom-name field hidden and submit with `custom_code` omitted. A 200 reuse response shows the existing link and its explicit rename action. A late lookup cannot replace the confirmed create or reuse result.

### Frontend test handoff

The separate frontend test chat covers keyboard use and the 360 px layout, creation and reuse, opening a short link and refreshing its count, pending and out-of-order checks, a taken name at save, stale rename drafts, and error feedback. Include Enter during a pending lookup with both 201 creation and 200 reuse. A late write response for a previous destination or an older list refresh must leave the active editor intact.

## Worker and API

- Keep one Python entry point with a small method and path dispatcher. Route `/` and built asset paths to the frontend. Route `/api/` to JSON handlers. Resolve a single public code through the Worker. An unknown public path returns readable HTML 404 and an unknown API path returns JSON 404. There is no catch-all frontend page for public codes.
- Validate request JSON and the original URL spelling at the HTTP boundary. Keep destination identity, URL serialization for redirection, and D1 operations separate. Accept the full eight-character generated alphabet on reads and enforce the narrower lowercase custom-name grammar on writes. Use the same destination key for lookup and creation.
- Return 201 for a newly stored destination and 200 for reuse. If two writes race, prefer a confirmed existing destination over reporting a name conflict. For a genuinely new destination, return 409 on a confirmed custom-name conflict and retry confirmed generated-code collisions within a fixed limit. Surface unexplained storage errors without labeling them name conflicts.
- Count a known short-link GET and resolve its destination in one write, then send a 302 with an uncached response. A missing code has no count change. A temporary storage failure returns a readable 503. Keep HEAD and API reads out of click counts.
- Guard changes to the current name with the captured revision. A stale request for a different name gets 409 with the latest link. Historical codes still redirect and remain occupied.

### Rename replay

If the requested name is already current for that link, return 200 with the current link and revision even when the supplied revision is stale. This leaves the stored data unchanged and handles retry after a lost response. A stale request for a different name returns 409 with the latest link.

### Worker test handoff

Exercise the local Worker over HTTP. Cover create and reuse, malformed requests and URL validation, a name collision at save, both stale rename outcomes, redirect status and headers, and a readable unknown-code 404. Check that ten successful concurrent GETs add ten clicks and that management reads and HEAD leave the count unchanged. Exercise actual D1 error mapping before treating simulated failures as verified.

## D1 storage

- `links` stores a stable ID, original destination, unique destination key, and shared click count. `link_codes` stores each public code with a unique exact-case name, its link ID, and issuance sequence. The most recently issued code is current. Its sequence is the link's revision and stays the same when clicks change.
- Use the two unique indexes for destination reuse and exact code lookup. Index link ID and descending issuance sequence for finding the current code. Keep the counter unindexed.
- Batch initial destination and code creation so a conflicting code leaves no partial destination. A rename compares the captured revision and inserts the new code within the same SQL statement. A redirect increments the shared link row atomically through any of its codes.
- Keep the first accepted URL spelling for display. Use a separate destination key to identify duplicates. The database compares that key exactly and both create and lookup use the same key rule. Keep the same local D1 state across a dev-server restart.

### Destination identity

Trim surrounding whitespace, lowercase the scheme and hostname in the lookup key, remove the default port for the scheme, and treat an empty path as `/`. Preserve nonempty path spelling, percent escapes, query order and repeated parameters, fragments, and explicit empty query or fragment delimiters. HTTP and HTTPS remain distinct.

`HTTPS://Example.org:443` and `https://example.org/` reuse one row. `https://example.org/#intro` and `https://example.org/#pricing` get separate rows. The display keeps the first validated, trimmed spelling. The Worker uses the same key rule for create and lookup. D1 compares the resulting keys exactly.

### D1 test handoff

Verify the migration contract with isolated SQLite data. Cover unique keys and codes, exact-case code reads, required link references, the current-code view, a shared count, rollback after a second insert fails, and survival across close and reopen. Include the destination identity examples in the test plan for the Worker normalizer. Keep SQL-level checks separate from claims about D1 bindings or browser behavior.

## First integrated proof

From a fresh local run, create a link, open it, and see one click on return. Rename it, open each code once, and restart against the same D1 state. The list should show one destination, the new name, and exactly three clicks. Also verify invalid input, a readable unknown-code 404, a stale two-tab rename, and concurrent clicks. Earlier SQLite checks are SQL evidence. Worker and browser verification is pending.

## Build and delivery order

1. Build the core through the real local Worker and D1. Get create, redirect, validation, the readable 404, and the list with persisted counts working before custom names.
2. Add custom names, advisory checks, and revision-guarded renames. Run the frontend, HTTP, and storage tests, then exercise the integrated browser flow against real local D1.
3. Protect time for a clean-clone run and a 1–3 minute demo. Show creation, the redirect, the updated count, invalid input, an unknown code, and a custom name or rename. Finish the README with working time, tested setup, verification and limitations. Finish the AI notes with the tools used, a consequential exchange, and a real correction. Preserve unsquashed commits and timestamped AI evidence.
