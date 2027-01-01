// @vitest-environment node
// The dashboard calls the API on its own address: the dev server sends /api on to
// the API. Real servers on free ports, and a stand-in for the API.
import { readFileSync } from "node:fs";
import http, { type IncomingHttpHeaders, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { createServer, type ProxyOptions, type UserConfig, type ViteDevServer } from "vite";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { createHttpApiClient } from "../src/api/client";
import config from "../vite.config";

interface Seen {
  method: string;
  url: string;
  headers: IncomingHttpHeaders;
  body: string;
}

const root = path.resolve(__dirname, "..");
const seen: Seen[] = [];
let api: Server;
let dashboard: ViteDevServer;
let base = "";
let apiPort = 0;

const listen = (server: Server) =>
  new Promise<number>((done) =>
    server.listen(0, "127.0.0.1", () => done((server.address() as AddressInfo).port))
  );

async function startDashboard(port: number, proxiedTo: number) {
  const before = process.env.QE_API_PORT;
  process.env.QE_API_PORT = String(proxiedTo);
  try {
    const server = await createServer({
      root,
      configFile: path.join(root, "vite.config.ts"),
      cacheDir: path.join(tmpdir(), `qe-vite-proxy-${process.pid}-${port}`),
      logLevel: "silent",
      optimizeDeps: { noDiscovery: true },
      server: { port, strictPort: true },
    });
    await server.listen();
    return server;
  } finally {
    if (before === undefined) delete process.env.QE_API_PORT;
    else process.env.QE_API_PORT = before;
  }
}

async function freePort() {
  const probe = http.createServer();
  const port = await listen(probe);
  await new Promise((done) => probe.close(done));
  return port;
}

beforeAll(async () => {
  vi.stubGlobal("window", globalThis); // the client sets its timeouts there
  api = http.createServer((request, response) => {
    let body = "";
    request.on("data", (part) => (body += part));
    request.on("end", () => {
      seen.push({ method: request.method!, url: request.url!, headers: request.headers, body });
      if (request.url === "/runs/r1/report.csv") {
        response.writeHead(200, {
          "Content-Type": "text/csv",
          "Content-Disposition": 'attachment; filename="report.csv"',
        });
        response.end(Buffer.from("﻿question,reply\nஎத்தனை?,21\n", "utf-8"));
      } else if (request.url === "/nope") {
        response.writeHead(401, { "Content-Type": "application/json" });
        response.end(JSON.stringify({ detail: "missing or wrong admin key" }));
      } else {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.end(JSON.stringify([]));
      }
    });
  });
  apiPort = await listen(api);
  const port = await freePort();
  dashboard = await startDashboard(port, apiPort);
  base = `http://127.0.0.1:${port}`;
}, 60_000);

afterAll(async () => {
  await dashboard?.close();
  await new Promise((done) => api.close(done));
});

describe("/api on the dashboard's address", () => {
  it("listens on 127.0.0.1 only and adds no cross-origin permission", () => {
    expect((dashboard.httpServer!.address() as AddressInfo).address).toBe("127.0.0.1");
    expect(dashboard.config.server.cors).toBe(false);
  });

  it("removes the prefix and passes the key, the body and the page's own Host and Origin", async () => {
    seen.length = 0;
    const client = createHttpApiClient(`${base}/api`, () => "the-admin-key");
    await client.listApps(5, true);
    await client.createApp({
      name: "shop",
      endpoint_url: "http://127.0.0.1:8001/chat",
      auth_env_var: "MOCK_APP_TEST_KEY",
    } as never);
    await fetch(`${base}/api/runs`, { method: "POST", headers: { Origin: base }, body: "{}" });

    expect(seen.map((s) => `${s.method} ${s.url}`)).toEqual([
      "GET /apps?limit=5&include_archived=true",
      "POST /apps",
      "POST /runs",
    ]);
    expect(seen[0].headers.authorization).toBe("Bearer the-admin-key");
    expect(JSON.parse(seen[1].body).name).toBe("shop");
    // The API decides from these whether a request is from this computer.
    expect(seen[0].headers.host).toBe(base.slice("http://".length));
    expect(seen[2].headers.origin).toBe(base);
    for (const request of seen) {
      expect(Object.keys(request.headers).filter((h) => /forwarded|real-ip/.test(h))).toEqual([]);
    }
  });

  it("passes on who sent a page and says so when it forwards for itself", async () => {
    seen.length = 0;
    await fetch(`${base}/api/apps`, { method: "POST", headers: { Origin: "http://evil.example" } });
    await fetch(`${base}/api/apps`, { headers: { "X-Forwarded-For": "203.0.113.9" } });
    // Neither is rewritten or dropped, so the API can refuse both.
    expect(seen[0].headers.origin).toBe("http://evil.example");
    expect(seen[1].headers["x-forwarded-for"]).toBe("203.0.113.9");
  });

  it("marks a request from another computer before the headers are copied", () => {
    // Not in the proxy's "proxyReq" event: it does not fire for a request with an
    // Expect header, and such a request would reach the API as a local one.
    const proxy = (config as UserConfig).server!.proxy!["^/api/"] as ProxyOptions;
    const from = (remoteAddress: string | undefined) => {
      const request = {
        socket: { remoteAddress },
        headers: { expect: "100-continue" } as Record<string, string>,
      };
      expect(proxy.bypass!(request as never, undefined, proxy)).toBeUndefined();
      return request.headers["x-forwarded-for"];
    };

    expect(from("192.168.1.20")).toBe("192.168.1.20");
    expect(from(undefined)).toBe("unknown");
    expect(from("127.0.0.1")).toBeUndefined();
    expect(from("::1")).toBeUndefined();
  });

  it("forwards a request with an Expect header", async () => {
    seen.length = 0;
    const status = await new Promise<number>((resolve, reject) => {
      const request = http.request(
        `${base}/api/apps`,
        { method: "POST", headers: { Expect: "100-continue", Origin: base } },
        (response) => {
          response.resume();
          resolve(response.statusCode ?? 0);
        }
      );
      request.on("error", reject);
      request.end("{}");
    });

    expect(status).toBe(200);
    expect(seen.map((s) => s.url)).toEqual(["/apps"]);
  });

  it("gives no other site permission to read what the API answers", async () => {
    const response = await fetch(`${base}/api/apps`, {
      headers: { Origin: "http://localhost:3000" },
    });
    expect(response.headers.get("access-control-allow-origin")).toBeNull();
  });

  it("refuses a host name that is not this computer's", async () => {
    seen.length = 0;
    const port = Number(new URL(base).port);
    const status = await new Promise<number>((done) =>
      http
        .get({ host: "127.0.0.1", port, path: "/api/apps", headers: { Host: "evil.example" } }, (r) => {
          r.resume();
          done(r.statusCode!);
        })
    );
    expect(status).toBe(403);
    expect(seen).toEqual([]);
  });

  it("downloads a report as it is, and passes an error's status and words on", async () => {
    const client = createHttpApiClient(`${base}/api`, () => "");
    const file = await client.fetchRunReportBlob("r1", "csv");
    expect(new Uint8Array(await file.arrayBuffer()).slice(0, 3)).toEqual(new Uint8Array([0xef, 0xbb, 0xbf]));
    expect(await file.text()).toContain("எத்தனை?,21");

    const refused = await fetch(`${base}/api/nope`);
    expect(refused.status).toBe(401);
    expect((await refused.json()).detail).toBe("missing or wrong admin key");
  });

  it("keeps the dashboard's own files and addresses that only start like /api", async () => {
    seen.length = 0;
    expect((await (await fetch(`${base}/src/api/client.ts`)).text())).toContain("createHttpApiClient");
    await fetch(`${base}/apiary`);
    expect(seen).toEqual([]);
  });

  it("says that the API cannot be reached when nothing answers there", async () => {
    const port = await freePort();
    const alone = await startDashboard(port, await freePort());
    try {
      const client = createHttpApiClient(`http://127.0.0.1:${port}/api`, () => "");
      await expect(client.listApps()).rejects.toMatchObject({
        status: 502,
        message: "Could not reach the API server. Make sure it is running and try again.",
      });
    } finally {
      await alone.close();
    }
  }, 60_000);
});

describe("every call of the dashboard's API client with VITE_API_URL=/api", () => {
  // Stands for any argument a method takes: an id, or an object with options.
  const any = { app_id: "x", suite_id: "x", size: 1, repeats: 1, toString: () => "x" };
  const client = createHttpApiClient("/api", () => "") as unknown as Record<
    string,
    (...args: unknown[]) => Promise<unknown>
  >;

  it.each(Object.keys(client))("%s", async (name) => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      asked.push(url);
      return new Response("{}", { status: 200 });
    });
    try {
      await client[name](any, any, any).catch(() => {});
    } finally {
      vi.unstubAllGlobals();
      vi.stubGlobal("window", globalThis);
    }
    expect(asked).toHaveLength(1);
    // On the dashboard's own address, and no trailing slash: the API would redirect
    // to the right path without the /api in front of it.
    expect(asked[0]).toMatch(/^\/api\/[^?]*[^/?](\?.*)?$/);
  });
});

describe("demo_apps/start_demo.ps1", () => {
  const script = readFileSync(path.join(root, "../demo_apps/start_demo.ps1"), "utf-8");

  it("points the dashboard at /api and the proxy at the API's port, on 127.0.0.1", () => {
    expect(script).toContain('$env:VITE_API_URL = "/api"');
    expect(script).toContain('$env:QE_API_PORT = "$ApiPort"');
    expect(script).toContain('"--host","127.0.0.1"');
    expect(script).toContain('"http://127.0.0.1:$UiPort/api/health"');
  });
});
