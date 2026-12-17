import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: /.*\.spec\.mjs/,
  timeout: 90000,
  workers: 1, // one Electron app and one test Engine at a time
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "screenshots/results.json" }]],
});
