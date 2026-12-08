import { defineConfig } from "@playwright/test";

const baseURL = process.env.PYSTAND_E2E_ORIGIN;
if (!baseURL || !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) {
  throw new Error("Start this suite with npm run test:e2e to use a disposable loopback Worker.");
}

export default defineConfig({
  testDir: "./tests/e2e",
  workers: 1,
  timeout: 30_000,
  use: {
    baseURL,
    browserName: "chromium",
    viewport: { width: 360, height: 800 },
    trace: "retain-on-failure",
  },
});
