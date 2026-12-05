import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

// Only aggregate, fictional benchmark measurements are bundled with the console.
const reports = new URL("../benchmarks/reports/", import.meta.url);
function snapshots() {
  const files = existsSync(reports) ? readdirSync(reports) : [];
  const csv = "phase3_candidate_comparison.csv";
  const classifier = files.includes(csv)
    ? readFileSync(new URL(csv, reports), "utf8")
    : "";
  return { classifier };
}
const proxy = {
  "/api": {
    target: process.env.SENTINEL_API_ORIGIN || "http://127.0.0.1:8000",
    changeOrigin: true,
  },
};
export default defineConfig({
  plugins: [react(), tailwind()],
  define: { __REPORTS__: JSON.stringify(snapshots()) },
  server: {
    host: "127.0.0.1",
    proxy,
    fs: { strict: true, allow: [fileURLToPath(new URL(".", import.meta.url))] },
  },
  preview: { host: "127.0.0.1", proxy },
});
