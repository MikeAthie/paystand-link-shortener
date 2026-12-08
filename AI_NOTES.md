# AI development notes

- **Tool and role.** We used OpenAI Codex to initialize the repository, research the local toolchain, and turn the challenge email into a verification and submission checklist.
- **First exchange.** Miguel asked to start with an empty commit, install the development tools and capture the requirements before implementing the app. The first commit was made on December 7, 2026 at 22:34 Mexico City time.
- **Initial decision.** Prepare Python with Cloudflare's Pywrangler and Wrangler, and Vite with TypeScript tooling. Keep the setup commit focused on tooling and documentation.
- **Consequential decision.** Miguel asked to prove create, redirect, counting, and persistence against local D1 before adding custom names. We built the generated-code flow and used separate chats to draft browser, HTTP, and storage tests.
- **Correction.** Codex initially converted D1 results as though they were raw JavaScript proxies and passed a converted array into the batch API. The first live list and create requests returned HTTP 500. The Worker log showed that the Python runtime had already converted the results to native values. Passing native Python arguments and reading the native results fixed both routes. We reran the live browser and HTTP checks and verified the saved counts after a server restart.
