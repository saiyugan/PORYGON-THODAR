// Manual check (not part of the automated suite): run one REAL Nemotron
// analysis from the desktop app against the user's own running Engine
// (ws://127.0.0.1:8765) and llama-server (http://127.0.0.1:8080).
// Read-only for both services: the app only listens to the Engine and sends
// one bounded summary to the model. Uses an isolated user-data folder.
//
//   set KHACKS_APP_EXE=...\dist\win-unpacked\KHacksMonitor.exe   (optional)
//   node tests/manual/real_nemotron.mjs
import { seedUserData, launchApp } from "../e2e/fixtures.mjs";
import { writeFileSync } from "node:fs";

const ud = seedUserData({
  lastPage: "ai",
  endpoints: { engine: "ws://127.0.0.1:8765", nemotron: "http://127.0.0.1:8080" },
});
const { app, win, problems } = await launchApp(ud);
const page = win.locator('[data-page="ai"]');
const t0 = Date.now();
await page.locator(".panel-head .status").first().waitFor();
await new Promise((r) => setTimeout(r, 65000)); // let a full 60 s window of Engine data accumulate
await win.getByRole("button", { name: "Analyse last 60 s" }).click();
const deadline = Date.now() + 200000;
let text = "";
while (Date.now() < deadline) {
  text = await page.innerText();
  if (/Numerical consistency check|not valid JSON|Timed out|Offline|failed/i.test(text) && !/Analysing/.test(text)) break;
  await new Promise((r) => setTimeout(r, 2000));
}
await win.screenshot({ path: "tests/manual/real-nemotron-result.png" });
writeFileSync("tests/manual/real-nemotron-result.txt", text);
console.log(text);
console.log("console problems:", JSON.stringify(problems));
console.log("total seconds:", ((Date.now() - t0) / 1000).toFixed(1));
await app.close();
