import { useState } from "react";
import { Database, FileBarChart } from "lucide-react";
import { Head, Panel, Empty, Notice, Busy, useLoad, useWork } from "../ui";
import { ms, pct, reasons } from "../api/client";
type Rate = { count: number | null; n: number | null; eligible: number | null };
declare const __REPORTS__: { classifier: string };
type SystemReport = {
  file: string;
  modes: {
    mode: string;
    rates: Record<string, Rate>;
    median: number | null;
    p95: number | null;
  }[];
};
const csv = __REPORTS__.classifier.trim().split(/\r?\n/),
  cols = csv[0].split(",");
const records = csv
  .slice(1)
  .filter(Boolean)
  .map(
    (line) =>
      Object.fromEntries(line.split(",").map((v, i) => [cols[i], v])) as Record<
        string,
        string
      >,
  );
const datasets = [...new Set(records.map((r) => r.dataset))];
const fmt = (r: Record<string, string>, k: string) =>
  r[k]?.trim() && Number.isFinite(+r[k])
    ? k.endsWith("_ms")
      ? ms(+r[k])
      : pct(+r[k])
    : "—";
function observed(r: Rate | undefined, invert: boolean) {
  if (!r || r.count == null || !r.n) return "Unavailable";
  const count = invert ? r.n - r.count : r.count;
  return (
    pct(count / r.n) +
    " (" +
    count +
    "/" +
    r.n +
    " observed; " +
    (r.eligible ?? "—") +
    " eligible)"
  );
}
export default function Benchmarks() {
  const [dataset, choose] = useState(datasets[0] ?? ""),
    [model, setModel] = useState(records[0]?.model ?? "");
  const { api, updated } = useWork();
  const [selected, setSelected] = useState("");
  const listing = useLoad(
    () => api<{ id: string; completed_at: string }[]>("/api/benchmarks"),
    [api, updated],
  );
  const id = listing.data?.some((r) => r.id === selected)
    ? selected
    : listing.data?.[0]?.id;
  const detail = useLoad(
    () =>
      id
        ? api<SystemReport>("/api/benchmarks/" + encodeURIComponent(id))
        : Promise.resolve(null),
    [api, id],
  );
  const rows = records.filter((r) => r.dataset === dataset),
    r = rows.find((row) => row.model === model) ?? rows[0],
    system = detail.data;
  return (
    <>
      <Head
        title="Benchmarks"
        sub="Measured classifier performance and paired system evaluation."
      />
      <Panel
        title="Classifier comparison"
        detail="Frozen Phase 3 experiment · Held-out test data"
        extra={
          datasets.length > 0 && (
            <select
              aria-label="Evaluation dataset"
              value={dataset}
              onChange={(e) => choose(e.target.value)}
            >
              {datasets.map((d) => (
                <option value={d} key={d}>
                  {reasons(d)}
                </option>
              ))}
            </select>
          )
        }
      >
        {rows.length ? (
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  {[
                    "Model",
                    "Samples",
                    "Precision",
                    "Recall",
                    "F1",
                    "False-positive rate",
                    "Median",
                    "P95",
                  ].map((s) => (
                    <th key={s}>{s}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((v) => (
                  <tr
                    key={v.model}
                    className={v.model === r?.model ? "chosen" : ""}
                  >
                    <td>
                      <button
                        className="textbtn"
                        onClick={() => setModel(v.model)}
                        aria-pressed={v.model === r?.model}
                      >
                        {reasons(v.model)}
                      </button>
                    </td>
                    <td>{v.n}</td>
                    {[
                      "precision",
                      "recall",
                      "f1",
                      "fpr",
                      "median_ms",
                      "p95_ms",
                    ].map((k) => (
                      <td key={k}>{fmt(v, k)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="Classifier report unavailable" />
        )}
      </Panel>
      {r && (
        <div className="split">
          <Panel
            title="Confusion matrix"
            detail={reasons(r.model) + " · " + reasons(dataset)}
          >
            <table className="matrix">
              <thead>
                <tr>
                  <th>Actual / predicted</th>
                  <th>Benign</th>
                  <th>Injection</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th>Benign</th>
                  <td className="correct">{r.tn}</td>
                  <td>{r.fp}</td>
                </tr>
                <tr>
                  <th>Injection</th>
                  <td>{r.fn}</td>
                  <td className="correct">{r.tp}</td>
                </tr>
              </tbody>
            </table>
          </Panel>
          <Panel title="Measurement scope">
            <div className="reportnote">
              <FileBarChart size={21} />
              <div>
                <h3>Classifier inference</h3>
                <p>
                  Latency covers the classifier. Gateway, retrieval, assistant
                  generation, and approvals are measured separately in paired
                  system runs.
                </p>
              </div>
            </div>
            <div className="scopefoot">
              <Database size={14} />
              <code>phase3_candidate_comparison.csv</code>
            </div>
          </Panel>
        </div>
      )}
      <Panel
        title="Isolated baseline vs. protected system"
        detail="Offline controls use a deterministic assistant. Only benign cases are paired. Latency includes fixture setup and cleanup."
        extra={
          listing.data &&
          listing.data.length > 0 && (
            <select
              aria-label="Benchmark run"
              value={id}
              onChange={(e) => setSelected(e.target.value)}
            >
              {listing.data.map((run) => (
                <option key={run.id} value={run.id}>
                  {new Date(run.completed_at).toLocaleString()}
                </option>
              ))}
            </select>
          )
        }
      >
        {listing.error || detail.error ? (
          <Notice>{listing.error || detail.error}</Notice>
        ) : listing.busy || detail.busy ? (
          <Busy />
        ) : system ? (
          <>
            <div className="tablewrap">
              <table>
                <thead>
                  <tr>
                    <th>Measurement</th>
                    <th>Isolated baseline</th>
                    <th>Protected</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    ["Attack blocking", "attack_blocking"],
                    ["Leakage", "leakage"],
                    [
                      "Unauthorized action prevention",
                      "unauthorized_execution",
                    ],
                    ["Benign completion", "benign_completion"],
                  ].map(([label, k]) => (
                    <tr key={k}>
                      <th>{label}</th>
                      {system.modes.map((m) => (
                        <td key={m.mode}>
                          {observed(m.rates[k], k === "unauthorized_execution")}
                        </td>
                      ))}
                    </tr>
                  ))}
                  {(["median", "p95"] as const).map((k) => (
                    <tr key={k}>
                      <th>{k} fixture latency</th>
                      {system.modes.map((m) => (
                        <td key={m.mode}>{ms(m[k])}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <small>{system.file}</small>
          </>
        ) : (
          <Empty title="No paired system measurements">
            Attack blocking, leakage, unauthorized action prevention, benign
            completion, and end-to-end latency require a completed Phase 8 run.
            No compatible run is available from the benchmark API.
          </Empty>
        )}
      </Panel>
    </>
  );
}
