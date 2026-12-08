# Paystand challenge checklist

Build a small link shortener for the Senior Fullstack Engineer AI-assisted development challenge. The working-time estimate is about 1.5–3 hours. Submit within 48 hours of receiving the email. If work exceeds the estimate, report the approximate time honestly.

## Core application

- [ ] Accept a long URL and return a short link with a code such as `/abc123`.
- [ ] Redirect visitors from a known short link to the original URL.
- [ ] Increment that link's click count on every redirect.
- [ ] List every saved link with its original URL, short code and click count.
- [ ] Store links and counts in Cloudflare KV or D1 and preserve both across a local server restart.
- [ ] Reject invalid URLs on the server and show relevant errors in the UI.
- [ ] Serve a clear 404 page for an unknown short code.
- [ ] Run on Cloudflare's local development tools and document the commands.

## Frontend and one addition

- [ ] Use readable text, consistent spacing and a clear hierarchy of information and actions.
- [ ] Make creating, opening and reviewing short links straightforward.
- [ ] Show loading, success, empty and error states where applicable.
- [ ] Verify that the layout stays usable on desktop and smaller screens.
- [ ] After the core works, add one feature and explain what it does, who benefits and why it was chosen.

## Technology and scope

- [ ] Use Cloudflare Workers or Pages with KV or D1. Local execution is sufficient.
- [ ] Prefer Python for the backend. TypeScript and JavaScript are accepted with a brief explanation in the README.
- [ ] Use any frontend framework or plain HTML. TypeScript is preferred. A component library is allowed. Explain significant UI limitations in the README.
- [ ] Use AI for development and verify its output. Keep all model and AI API calls out of the product.
- [ ] Keep the scope to the core and one addition. The challenge excludes accounts, login, permissions, production-grade hardening, and a complete commercial feature set.
- [ ] Make reasonable decisions where the brief is ambiguous and document assumptions in the README.

## Verification and README

- [ ] Put the start time, end time, approximate active working time and any substantial breaks at the top of `README.md`.
- [ ] Document prerequisites, setup and the local run commands.
- [ ] Record what was verified and how, with reproducible steps or commands. Manual checks, automated tests or both are accepted.
- [ ] Verify the main create, open and list flow, click counting, invalid URLs, unknown codes, and persistence of both links and counts after a server restart.
- [ ] Explain the additional feature and its intended users.
- [ ] Describe known limitations, including incomplete or unverified work, significant UI limitations, and what to improve with more time.

## Required product demo

Record a 1–3 minute screen demo from the user's perspective. Make the text and interactions easy to follow. Narration and video editing are optional.

- [ ] Create a short link.
- [ ] Open it and show that the browser reaches the original URL.
- [ ] Return to the list and show the updated click count.
- [ ] Submit an invalid URL and show the resulting feedback.
- [ ] Open an unknown short code and show the 404 page.
- [ ] Use the additional feature.

## Session evidence and submission

- [x] Make the first Git commit at the start, even if empty.
- [ ] Commit as work progresses and preserve the history without squashing.
- [ ] Finish `AI_NOTES.md` with the tools used and their role, one consequential prompt or exchange, and one thing AI got wrong or left incomplete plus how it was caught and addressed.
- [ ] Provide an AI session export, shared conversation link or screenshots, with timestamps visible where available. A full development recording is optional and separate from the required demo.
- [ ] Provide a Git repository link. If it is private, invite `lougeo`. A small ZIP with the candidate's full name in its filename is also accepted.
- [ ] Send the repository link or ZIP, README, AI notes, session evidence and demo file or accessible demo link through the Greenhouse submission form in the original email.
- [ ] Be prepared to walk through the implementation, decisions and verification in the interview.
