import { existsSync } from "node:fs";
import { defineConfig } from "@playwright/test";

const EDGE_WINDOWS =
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const localExecutable =
  process.env.PW_EXECUTABLE_PATH ||
  (!process.env.CI && process.platform === "win32" && existsSync(EDGE_WINDOWS)
    ? EDGE_WINDOWS
    : undefined);

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:5199",
    headless: true,
    launchOptions: localExecutable
      ? { executablePath: localExecutable }
      : undefined,
    trace: "retain-on-failure",
  },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 5199 --strictPort",
    url: "http://127.0.0.1:5199",
    env: {
      VITE_USE_MOCK: "true",
      VITE_PORT: "5199",
    },
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
