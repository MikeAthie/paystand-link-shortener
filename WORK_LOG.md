# Paystand URL shortener work log

Dates and times are in Mexico City time. Discovery time is an estimate. Implementation timestamps identify milestones, and active implementation and QA time are tracked separately.

## Discovery and design

**People and stage.** Miguel Athie and ChatGPT completed discovery, drafted the three design specifications, and exercised the proposed SQL. The local Cloudflare app, Git commits, product verification, and recording belong to the implementation session.

**Active time.** Miguel estimates about half an hour, roughly **30–45 minutes**, of active participation in scope, UX, architecture, and specification discussions. He did not track the session with a timer. The conversation began while he was boxing. The estimate excludes time spent boxing or away and time when AI researched, drafted, or ran checks independently.

### Decisions from the design session

1. **Start from the assignment.** Paystand requested a locally runnable shortener with link creation, redirects, one click per redirect, a link list, restart persistence, server-side URL validation, and a readable HTTP 404. The assessment also asks for a polished frontend, one product addition, and evidence of AI-assisted development and verification. Miguel requested research on open-source shorteners, interfaces, and Cloudflare implementations. A Deep Research session was initiated. The handoff contains no completed report to attribute findings to.
2. **Design for testable behavior.** Miguel divided the work into discovery and scope, design and architecture, test-driven development, and local deployment and QA. He challenged the initial 20-minute design budget, saying, “If we determine things right that pretty much gets translated into tests”. The revised three-hour budget allocated 15, 65, 60, and 40 minutes respectively. These were planning figures. The specs defined observable behavior for races and uncertain write outcomes.
3. **Count visits through the short link.** Miguel considered counting repeat visitors once and asked about idempotency keys. Paystand's brief settled the metric. Two visits through a short link count twice. Refreshing the destination, reading the list, and checking a name each add zero. The design distinguishes tracking a visitor from recognizing a retry of one operation. D1 increments the count and returns the destination in one statement. An ambiguous response after a possible commit calls for avoiding a blind retry. Missing codes return 404 and temporary D1 unavailability returns 503 when the Worker can respond.
4. **Keep the local stack small.** The design uses a stateless Python Worker, local D1, and React with TypeScript on one origin. Miguel considered Loki and Grafana, a recently opened cache, a load balancer, and prioritizing availability during a partition. The design uses ordinary Worker diagnostics and keeps redirect handling and counting together. Caching destination URLs would still leave a D1 write per counted visit. Cached redirects with asynchronous analytics were discussed as a future availability tradeoff. The application makes zero AI calls.
5. **Pick custom short links as the addition.** The discussion considered custom aliases and provisionally chose **Last opened**. Miguel then proposed pasting a destination, seeing its existing link, and choosing or changing its public name. **Last opened** moved to the backlog. The resulting model uses one link and one counter per normalized destination. A rename adds a new public code while keeping previously shared addresses working.
6. **Make availability advisory.** Miguel chose Scandinavian design, Zod validation, and separate 350 ms debounces for destination lookup and name availability. The spec uses a white-and-ink interface with visible labels, one primary action, and readable desktop and mobile rows. A new destination reveals the optional name field. An existing destination shows its current link and an explicit rename action. Stale checks cannot overwrite the form, and D1 settles conflicts at save time. [Scandinavian design guidance](https://github.com/ericzakariasson/scandinavian-design/blob/main/skills/scandinavian-design/SKILL.md)
7. **Turn the design into contracts.** The discovery draft proposed eight case-sensitive Base64url characters derived from the first six bytes of a SHA-256 digest over a fresh nonce and destination. The schema separates the stable destination and count in `links` from append-only codes in `link_codes`. Unique indexes enforce destination identity and code ownership. A composite index finds the most recently issued code. Miguel asked whether a hash table could speed up lookup. The query plan showed that SQLite already seeks the normalized URL directly through its unique index. The code generator and the lookup index serve separate purposes.

### AI correction during specification review

The first AI-written frontend spec told a rename to submit the latest known revision. In a two-tab walkthrough, a background refresh in tab A could advance that revision while its editor was open. If tab B had saved in the meantime, A could then overwrite a change the person had never reviewed.

The revised spec captures the revision when the editor opens. Background refreshes can update surrounding data while the draft keeps its starting revision. A later save for a different name receives a conflict and preserves the draft for review. This correction was made in the specification. The two-tab browser check was pending at handoff. [AI development notes](AI_NOTES.md)

### Evidence at the discovery handoff

| Check | Observed result |
| --- | --- |
| Proposed migration and statements in file-backed SQLite 3.53.1 with foreign keys enabled | Competing creates produced one destination. A forced code collision rolled back the destination insert. A competing rename had one winner. Old and current codes found the same counter. |
| Concurrent counts and reopening the database | Ten visits through the old and current codes added exactly ten clicks. The count and records survived closing and reopening SQLite. |
| Query plans | Destination and public-code lookups used their unique indexes. The current-code lookup used the composite index without a temporary sort. |
| Encoding | Python produced eight URL-safe characters from six digest bytes. JavaScript URL serialization was checked with internationalized destinations. The generated pattern accepted `-_A--z09`, which falls outside the custom-name grammar. |

The SQL checks were design evidence. A clean clone, actual Worker and D1 error mapping, HTTP responses, responsive and keyboard interaction, a stale browser edit, and persistence across a real Pywrangler restart were still open at handoff.

### Handoff material and acceptance case

- `frontend.md` described layout, validation, interaction states, and browser acceptance cases. `worker-api.md` covered endpoints, errors, concurrency, and local execution. `database.md` held the schema, SQL, index observations, and acceptance fixture.
- The handoff also referenced `discovery-scope-prompt.md`, `custom-short-link-flow.png`, and the earlier `shortener-architecture.png` for the provisional **Last opened** design. The audited Markdown specs drove the implementation handoff. Later decisions are recorded in the [project design](design.md).
- The end-to-end fixture starts with `/spring-demo`. Open it once, rename to `/summer-demo`, and open each code once. Restart against the same local D1 state. Expect one row, `/summer-demo`, and exactly three clicks. One more visit through `/spring-demo` should raise the count to four.
- The handoff recorded a deadline of **Wednesday, December 9, 2026 at 5:20 p.m.**, based on the displayed receipt time and the 48-hour window. Submission evidence includes unsquashed commits, working time and breaks, timestamped AI evidence where available, a README, AI notes, and a 1–3 minute product demo. [Challenge checklist](challenge-feats.md)

## Implementation and QA

| Date and time | Milestone | Evidence |
| --- | --- | --- |
| Dec 7, 22:34:39 | Initialized the repository with an empty commit. | `ebf4db7` |
| Dec 7, 22:36:15 | Added tooling, the challenge checklist, and initial AI notes. | `e786960` |
| Dec 7, about 22:56 | Started core implementation after recording the design decisions. | Estimate from the implementation session |
| Dec 7, 23:03–23:05 | Recorded the approved design and contract tests, committed the generated-link core, and documented the clean-clone run. The approved generator uses eight random Base64url characters, superseding the nonce-and-hash discovery draft. | `973531e`, `6a6b8b6`, `01d2fe0`, `2f99ef6` |
| Dec 7, 23:07:34 | Committed backend unit contracts and the custom-link and revision-guarded rename implementation. | `b8512f0`, `c524cea` |
| Dec 7, 23:11:18–23:12:45 | Opened the draft PR for the generated-link core. GitHub Actions passed the frontend and Worker checks, then published both build artifacts. | [PR #1](https://github.com/MikeAthie/paystand-link-shortener/pull/1) and [Actions run](https://github.com/MikeAthie/paystand-link-shortener/actions/runs/47992290895) |

The core was built and exercised with `npm run build`, `uv run --locked pywrangler d1 migrations apply shortener --local`, and `uv run --locked pywrangler dev`. Chromium covered creation, a real redirect, count refresh, invalid input, and a readable 404. Live HTTP checks recorded ten concurrent redirects adding ten clicks. Both verified links retained their codes and counts after a full Worker restart. CI later reproduced the core persistence check with `uv run --locked python tests/http/check_core.py`.

The implementation session's README also records a later local Worker and D1 run of the custom-name acceptance fixture. The listed link carried `summer-demo` and three clicks after restart. A subsequent GET through the old name raised the count to four. That is HTTP evidence from the running product. The later Chromium acceptance run exercised the two-tab case against the local Worker. The first write won, and the stale editor kept its draft and asked for review. [Setup and verification](README.md)

Final acceptance commands are documented in [QA.md](QA.md). The live HTTP fixture proved exactly three clicks after restart and exactly four after following the old code again. The 360 px browser scenario followed real redirects, checked the shared count, and exercised invalid input and the 404 page.
