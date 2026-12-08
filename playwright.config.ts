import { defineConfig } from "@playwright/test";

const viteURL = "http://127.0.0.1:4173";
const baseURL = process.env.PLAYWRIGHT_BASE_URL || viteURL;

export default defineConfig({
  testDir: "./tests/frontend",
  timeout: 15_000,
  use: {
    baseURL,
    browserName: "chromium",
    trace: "retain-on-failure",
  },
  webServer: process.env.PLAYWRIGHT_BASE_URL
    ? undefined
    : {
        command: "npm exec -- vite --host 127.0.0.1 --port 4173 --strictPort",
        url: viteURL,
        timeout: 15_000,
      },
});
