import { defineConfig } from "@playwright/test";
// STV-T009 evidence probe configuration (not part of the product regression suite).
export default defineConfig({
  testDir: ".",
  testMatch: "*.probe.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 240000,
  expect: { timeout: 10000 },
  reporter: [["list"], ["json", { outputFile: process.env.STUDIO_BROWSER_REPORT || "test-results/probe-report.json" }]],
  outputDir: process.env.STUDIO_BROWSER_OUTPUT || "test-results/probe",
  use: { browserName: "chromium", actionTimeout: 15000, trace: "off", screenshot: "only-on-failure", video: "off" },
});
