import { defineConfig } from "@playwright/test";
// DX-T009 live browser procedures (headless Chromium from the local Playwright cache).
export default defineConfig({
  testDir: ".",
  testMatch: "browser.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 600000,
  expect: { timeout: 15000 },
  reporter: [["list"], ["json", { outputFile: process.env.STUDIO_BROWSER_REPORT || "browser-report.json" }]],
  outputDir: process.env.STUDIO_BROWSER_OUTPUT || "browser-output",
  use: { browserName: "chromium", actionTimeout: 15000, viewport: { width: 1440, height: 900 }, trace: "off", screenshot: "only-on-failure", video: "off" },
});
