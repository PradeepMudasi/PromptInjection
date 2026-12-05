import { useEffect, useState } from "react";
import { Search, ChevronLeft, ChevronRight } from "lucide-react";
import {
  Badge,
  Details,
  Empty,
  Head,
  Panel,
  Refresh,
  Notice,
  useWork,
} from "../ui";
import {
  reasons,
  severity,
  time,
  ms,
  pct,
  message,
  type EventRow,
} from "../api/client";
function query() {
  return new URLSearchParams(location.hash.split("?")[1]).get("request") ?? "";
}
export default function AuditLogs() {
  const { api, events, refresh, loading, updated } = useWork();
  // Freeze the loaded window while paging further back. A manual refresh returns to live events.
  const [archive, setArchive] = useState<{
    rows: EventRow[];
    offset: number;
    more: boolean;
  } | null>(null);
  const [reading, setReading] = useState(false),
    [readError, setReadError] = useState("");
  const loaded = archive?.rows ?? events;
  async function readOlder() {
    setReading(true);
    setReadError("");
    const offset = archive?.offset ?? loaded.length;
    try {
      const next = await api<EventRow[]>(
        "/api/audit?limit=200&offset=" + offset,
      );
      const unique = new Map([...loaded, ...next].map((e) => [e.id, e]));
      setArchive({
        rows: [...unique.values()],
        offset: offset + next.length,
        more: next.length === 200,
      });
    } catch (e) {
      setReadError(message(e));
    } finally {
      setReading(false);
    }
  }
  const [q, search] = useState(query),
    [src, source] = useState(""),
    [dec, decision] = useState(""),
    [sev, setSev] = useState(""),
    [date, setDate] = useState(""),
    [page, go] = useState(0);
  useEffect(() => {
    const h = () => {
      if (location.hash.startsWith("#audit")) {
        search(query());
        if (query()) {
          source("");
          decision("");
          setSev("");
          setDate("");
        }
        go(0);
      }
    };
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);
  useEffect(() => go(0), [q, src, dec, sev, date]);
  const rows = loaded.filter(
    (e) =>
      (!src || src === e.source_type) &&
      (!dec || dec === e.decision) &&
      (!sev || sev === severity(e)) &&
      (!date ||
        new Date(e.created_at).toDateString() ===
          new Date(date + "T00:00:00").toDateString()) &&
      [e.request_id, e.id, e.stage, e.reason_code, e.asset_id].some((v) =>
        v?.toLowerCase().includes(q.toLowerCase()),
      ),
  );
  const pages = Math.max(1, Math.ceil(rows.length / 15)),
    current = Math.min(page, pages - 1);
  return (
    <>
      <Head
        title="Audit logs"
        sub="Trace policy decisions, inspection stages, and simulated operations."
      >
        <Refresh
          onClick={() => {
            setArchive(null);
            setReadError("");
            refresh();
          }}
          busy={loading || reading}
        />
      </Head>
      <Panel
        title="Security events"
        detail={
          loaded.length +
          " scoped events loaded. Filters apply to these records."
        }
      >
        <div className="filters">
          <label className="search">
            <Search size={15} />
            <input
              aria-label="Search events"
              type="search"
              placeholder="Search request ID, reason, asset…"
              value={q}
              onChange={(e) => search(e.target.value)}
            />
          </label>
          {[
            {
              label: "Source",
              v: src,
              set: source,
              opts: [...new Set(loaded.map((e) => e.source_type))],
            },
            {
              label: "Decision",
              v: dec,
              set: decision,
              opts: ["allow", "block", "review", "redact", "error"],
            },
            {
              label: "Severity",
              v: sev,
              set: setSev,
              opts: ["High", "Medium", "Informational"],
            },
          ].map((f) => (
            <select
              aria-label={f.label}
              value={f.v}
              key={f.label}
              onChange={(e) => f.set(e.target.value)}
            >
              <option value="">{f.label} · All</option>
              {f.opts.map((o) => (
                <option key={o}>{o}</option>
              ))}
            </select>
          ))}
          <input
            type="date"
            aria-label="Event date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </div>
        {rows.length ? (
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Event / correlation</th>
                  <th>Source</th>
                  <th>Stage</th>
                  <th>Decision</th>
                  <th>Severity</th>
                  <th>Time</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(current * 15, current * 15 + 15).map((e) => (
                  <tr key={e.id}>
                    <td>
                      <details>
                        <summary>{reasons(e.reason_code)}</summary>
                        <Details
                          rows={[
                            ["Request", <code>{e.request_id}</code>],
                            ["Event", <code>{e.id}</code>],
                            ["Asset", e.asset_id],
                            ["Actor role", e.actor_role],
                            ["Elapsed", ms(e.elapsed_ms)],
                            ["Probability", pct(e.score)],
                            ["Model", e.model_version],
                            ["Policy", e.policy_version],
                            ["Action", e.action_id],
                            ["Chunk", e.chunk_id],
                          ]}
                        />
                      </details>
                      <code>{e.request_id.slice(0, 12)}</code>
                    </td>
                    <td>{reasons(e.source_type)}</td>
                    <td>{reasons(e.stage)}</td>
                    <td>
                      <Badge value={e.decision} />
                    </td>
                    <td>{severity(e)}</td>
                    <td>{time(e.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title={
              updated
                ? "No matching events"
                : loading
                  ? "Loading events…"
                  : "Audit feed unavailable"
            }
          />
        )}
        {readError && <Notice>{readError}</Notice>}
        {(archive?.more ?? events.length >= 1000) && (
          <button disabled={reading} onClick={readOlder}>
            {reading ? "Loading earlier events..." : "Load earlier events"}
          </button>
        )}
        <div className="pager">
          <small>{rows.length} matching events</small>
          <div>
            <button
              className="icon"
              aria-label="Previous page"
              disabled={!current}
              onClick={() => go(current - 1)}
            >
              <ChevronLeft size={15} />
            </button>
            <span>
              {current + 1} / {pages}
            </span>
            <button
              className="icon"
              aria-label="Next page"
              disabled={current + 1 >= pages}
              onClick={() => go(current + 1)}
            >
              <ChevronRight size={15} />
            </button>
          </div>
        </div>
      </Panel>
    </>
  );
}
