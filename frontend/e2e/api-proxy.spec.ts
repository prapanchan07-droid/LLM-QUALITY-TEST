// A real browser on a dashboard that may reach only its own address, as in the
// Claude desktop app's built-in browser. The dashboard's dev server passes /api on
// to a stand-in API.
import http, { type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { createServer, type ViteDevServer } from "vite";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SETTINGS = ["VITE_USE_MOCK", "VITE_API_URL", "QE_API_PORT"] as const;
let api: Server;
let dashboard: ViteDevServer;
let base = "";

const listen = (server: Server) =>
  new Promise<number>((done) =>
    server.listen(0, "127.0.0.1", () => done((server.address() as AddressInfo).port))
  );

test.beforeAll(async () => {
  api = http.createServer((request, response) => {
    const allowed = request.headers.authorization === "Bearer browser-key";
    const answer =
      request.url === "/me"
        ? { user_id: null, operator: true, sign_in: false }
        : request.url?.startsWith("/apps?")
          ? [{ id: "a1", name: "Behind The Proxy", created_at: "2026-12-31T00:00:00Z" }]
          : [];
    response.writeHead(allowed ? 200 : 401, { "Content-Type": "application/json" });
    response.end(JSON.stringify(allowed ? answer : { detail: "missing or wrong admin key" }));
  });
  const apiPort = await listen(api);
  const probe = http.createServer();
  const port = await listen(probe);
  await new Promise((done) => probe.close(done));

  // As demo_apps/start_demo.ps1 sets them.
  const before = SETTINGS.map((name) => [name, process.env[name]] as const);
  Object.assign(process.env, { VITE_USE_MOCK: "false", VITE_API_URL: "/api", QE_API_PORT: String(apiPort) });
  try {
    dashboard = await createServer({
      root,
      configFile: path.join(root, "vite.config.ts"),
      cacheDir: path.join(tmpdir(), `qe-vite-e2e-${process.pid}`),
      logLevel: "silent",
      server: { port, strictPort: true },
    });
    await dashboard.listen();
  } finally {
    for (const [name, value] of before) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  }
  base = `http://127.0.0.1:${port}`;
});

test.afterAll(async () => {
  await dashboard?.close();
  await new Promise((done) => api.close(done));
});

test("the dashboard reaches the API through its own address alone", async ({ page }) => {
  const elsewhere: string[] = [];
  await page.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === base) return route.continue();
    elsewhere.push(route.request().url());
    return route.abort();
  });

  await page.goto(base);
  // The form of the sign-in screen: the header has a key box of its own until the API
  // has answered that a key is needed.
  await page.getByTestId("local-admin-key-form").getByLabel("Admin key").fill("browser-key");
  await page.getByRole("button", { name: "Apply key" }).click();
  await page.getByRole("button", { name: "Apps", exact: true }).click();
  await expect(page.getByText("Behind The Proxy").first()).toBeVisible();

  expect(elsewhere).toEqual([]);
});
