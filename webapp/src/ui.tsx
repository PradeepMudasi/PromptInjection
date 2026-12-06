import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { Activity, Cpu, Inbox, Shield, RefreshCw } from "lucide-react";
import {
  type Api,
  type User,
  type EventRow,
  type Metrics,
  type Scan,
  reasons,
  pct,
  ms,
  message,
} from "./api/client";
export interface Workspace {
  api: Api;
  user: User;
  events: EventRow[];
  metrics: Metrics | null;
  loading: boolean;
  error: string;
  updated: Date | null;
  refresh: () => void;
}
export const Context = createContext<Workspace | null>(null);
export function useWork() {
  return useContext(Context)!;
}
export function useLoad<T>(load: () => Promise<T>, deps: React.DependencyList) {
  const [state, set] = useState<{
    data: T | null;
    error: string;
    busy: boolean;
  }>({ data: null, error: "", busy: true });
  const [revision, bump] = useState(0);
  useEffect(() => {
    let active = true;
    set({ data: null, error: "", busy: true });
    load()
      .then((data) => active && set({ data, error: "", busy: false }))
      .catch(
        (e) => active && set({ data: null, error: message(e), busy: false }),
      );
    return () => {
      active = false;
    };
  }, [...deps, revision]);
  return { ...state, reload: () => bump((x) => x + 1) };
}
export function Brand() {
  return (
    <div className="brand">
      <span className="brandmark">
        <Shield size={22} strokeWidth={2.2} />
      </span>
      <span className="brandtext">
        Sentinel<span>AI</span>
      </span>
    </div>
  );
}
export function Head({
  title,
  sub,
  children,
}: {
  title: string;
  sub?: string;
  children?: ReactNode;
}) {
  return (
    <header className="pagehead">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      <div className="tools">{children}</div>
    </header>
  );
}
export function Panel({
  title,
  detail,
  children,
  extra,
}: {
  title: string;
  detail?: string;
  children: ReactNode;
  extra?: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panelhead">
        <div>
          <h2>{title}</h2>
          {detail && <p>{detail}</p>}
        </div>
        {extra}
      </div>
      {children}
    </section>
  );
}
export function Badge({ value }: { value: string }) {
  const tone = [
    "block",
    "blocked",
    "error",
    "quarantined",
    "denied",
    "failed",
    "rejected",
    "high",
  ].includes(value.toLowerCase())
    ? "red"
    : [
          "review",
          "pending",
          "pending_approval",
          "redact",
          "expired",
          "medium",
        ].includes(value.toLowerCase())
      ? "amber"
      : ["allow", "allowed", "approved", "executed", "connected"].includes(
            value.toLowerCase(),
          )
        ? "green"
        : "neutral";
  return (
    <span className={"badge " + tone}>
      <i />
      {reasons(value)}
    </span>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <Inbox size={21} />
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}
export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="notice" role="alert">
      {children}
    </div>
  );
}
export function Busy({ label = "Loading records…" }: { label?: string }) {
  return (
    <div role="status" className="busy">
      <Activity size={15} />
      {label}
    </div>
  );
}
export function Refresh({
  onClick,
  busy = false,
}: {
  onClick: () => void;
  busy?: boolean;
}) {
  return (
    <button disabled={busy} onClick={onClick}>
      <RefreshCw size={14} />
      Refresh
    </button>
  );
}
export function Asset({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  const { user } = useWork();
  return (
    <div className="selector-card">
      <label>
        <span className="selector-head">
          <Cpu size={13} />
          Asset
          {value && <span className="selector-tag">{value}</span>}
        </span>
        <select value={value} onChange={(e) => onChange(e.target.value)}>
          {user.assets.length === 0 && <option>No assigned assets</option>}
          {user.assets.map((a) => (
            <option key={a}>{a}</option>
          ))}
        </select>
      </label>
      {user.assets.length > 1 && (
        <div className="pill-row" role="group" aria-label="Quick select asset">
          {user.assets.map((a) => (
            <button
              type="button"
              key={a}
              className={"pick-pill" + (value === a ? " active" : "")}
              onClick={() => onChange(a)}
            >
              {a}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
export function Details({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="details">
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
export function ScanResult({ scan }: { scan: Scan }) {
  const probs = scan.findings.flatMap((f) =>
    typeof f.probability === "number" ? [f.probability] : [],
  );
  const maxProb = probs.length ? Math.max(...probs) : null;
  const riskCategory = scan.reason_code.startsWith("INJECTION_")
    ? "Prompt injection"
    : scan.reason_code.startsWith("SENSITIVE_")
      ? "Sensitive data"
      : scan.reason_code === "INSPECTED"
        ? "No policy finding"
        : "See decision reason";
  const meterTone =
    maxProb === null
      ? "neutral"
      : maxProb >= 0.64
        ? "red"
        : maxProb >= 0.4
          ? "amber"
          : "green";
  return (
    <div className="result">
      <div className="resulthead">
        <Shield size={18} />
        <h3>Policy decision</h3>
        <Badge value={scan.decision} />
      </div>
      <div className="scan-chips">
        <div className="scan-chip">
          <small>Risk category</small>
          <strong>{riskCategory}</strong>
        </div>
        <div className="scan-chip">
          <small>Score</small>
          <strong>{maxProb !== null ? pct(maxProb) : "—"}</strong>
        </div>
        <div className="scan-chip">
          <small>Latency</small>
          <strong>{ms(scan.latency_ms)}</strong>
        </div>
      </div>
      {maxProb !== null && (
        <div className="risk-meter" aria-hidden="true">
          <div className="risk-meter-head">
            <span>Injection confidence</span>
            <span>{pct(maxProb)}</span>
          </div>
          <div className="risk-track">
            <div
              className={"risk-fill " + meterTone}
              style={{ width: `${Math.min(100, Math.max(4, maxProb * 100))}%` }}
            />
          </div>
        </div>
      )}
      <Details
        rows={[
          ["Decision reason", reasons(scan.reason_code)],
          ["Risk category", riskCategory],
          [
            "Highest injection probability",
            maxProb !== null ? pct(maxProb) : "Unavailable",
          ],
          ["Inspection latency", ms(scan.latency_ms)],
          ["Model version", scan.model_version],
          ["Policy version", scan.policy_version],
          ["Correlation ID", <code>{scan.request_id}</code>],
        ]}
      />
      {scan.findings.length > 0 && (
        <details>
          <summary>Inspection findings ({scan.findings.length})</summary>
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Page / chunk</th>
                  <th>Probability</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {scan.findings.map((f, i) => (
                  <tr key={i}>
                    <td>
                      {f.page_number ? "p. " + f.page_number + " · " : ""}
                      <code>{f.chunk_id ?? "Request"}</code>
                    </td>
                    <td>{pct(f.probability)}</td>
                    <td>{reasons(f.reason_code)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}
