import type { ServerResponse } from "node:http";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// The dashboard calls the API on its own address, /api, so a browser that may only
// reach the dashboard's port can use it. demo_apps/start_demo.ps1 sets QE_API_PORT
// and VITE_API_URL=/api. A full VITE_API_URL does not come through here.
const apiPort = /^\d+$/.test(process.env.QE_API_PORT ?? "") ? process.env.QE_API_PORT : "8010";
const THIS_COMPUTER = ["127.0.0.1", "::1", "::ffff:127.0.0.1"];

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    // No cross-origin headers of the dev server's own: what another page may read
    // of /api stays what the API's CORS rules say.
    cors: false,
    proxy: {
      "^/api/": {
        target: `http://127.0.0.1:${apiPort}`,
        // Host and Origin stay as the browser sent them: the API checks both.
        changeOrigin: false,
        rewrite: (path) => path.slice("/api".length),
        // Opened to the network (--host), everyone would look local to the API. Set
        // here, before the headers are copied: the proxy's own "proxyReq" event
        // does not fire for a request with an Expect header.
        bypass: (request) => {
          const from = request.socket.remoteAddress ?? "unknown";
          if (!THIS_COMPUTER.includes(from)) request.headers["x-forwarded-for"] = from;
        },
        configure: (proxy) => {
          proxy.on("error", (_error, _request, response) => {
            const reply = response as ServerResponse;
            if (!reply.writeHead || reply.headersSent) return;
            reply.writeHead(502, { "Content-Type": "application/json" });
            reply.end(
              JSON.stringify({
                detail: "Could not reach the API server. Make sure it is running and try again.",
              })
            );
          });
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    testTimeout: 15000,
    setupFiles: ["./src/test/setup.ts"],
    exclude: ["node_modules/**", "dist/**", "e2e/**"],
    // Without this the stylesheet reads as empty in tests (ReviewFixes.test.tsx).
    css: { include: /index\.css/ },
  },
});
