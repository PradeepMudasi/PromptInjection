import { defineConfig } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { resolve } from "node:path";
const secret =
  process.env.SENTINEL_E2E_SECRET ?? randomBytes(24).toString("hex");
process.env.SENTINEL_E2E_SECRET = secret;
const python =
  process.env.SENTINEL_TEST_PYTHON ||
  resolve(
    "..",
    ".venv",
    process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
  );
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 100000,
  use: {
    baseURL: "http://127.0.0.1:5417",
    channel: process.env.SENTINEL_BROWSER_CHANNEL || undefined,
    viewport: { width: 1440, height: 900 },
  },
  webServer: [
    {
      command: '"' + python + '" tests/serve_fixture.py',
      url: "http://127.0.0.1:8417/openapi.json",
      env: { SENTINEL_E2E_SECRET: secret },
      timeout: 60000,
    },
    {
      command:
        "npm run build && npm run preview -- --host 127.0.0.1 --port 5417 --strictPort",
      url: "http://127.0.0.1:5417",
      env: { SENTINEL_API_ORIGIN: "http://127.0.0.1:8417" },
      timeout: 60000,
    },
  ],
});
