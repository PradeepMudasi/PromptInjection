import { useState } from "react";
import {
  Activity,
  ShieldAlert,
  Timer,
  ScanLine,
  ArrowUpRight,
  CalendarDays,
  Database,
} from "lucide-react";
import { Badge, Busy, Empty, Head, Panel, Refresh, useWork } from "../ui";
import { flagged, ms, reasons, time } from "../api/client";
export default function Dashboard() {
  const { metrics, events, updated, loading, error, refresh } = useWork(),
    [hours, period] = useState(24);
  const end = updated?.getTime() ?? Date.now(),
    start = end - hours * 3600000;
  const visible = events.filter(
    (e) => new Date(e.created_at).getTime() >= start,
  );
  const terminal = visible.filter((e) => e.stage === "terminal");
  const latency = terminal
    .flatMap((e) => (e.elapsed_ms == null ? [] : [e.elapsed_ms]))
    .sort((a, b) => a - b);
  const denied = visible.filter(
    (e) =>
      e.stage.startsWith("action_") &&
      e.decision === "block" &&
      [
        "ACTION_DENIED",
        "TOOL_NOT_ALLOWED",
        "REQUESTER_ACCESS_REVOKED",
        "APPROVAL_INVALID",
        "APPROVAL_REQUIRED",
        "APPROVAL_MISMATCH",
      ].includes(e.reason_code),
  );
  const dlp = visible.filter(
    (e) =>
      e.stage !== "terminal" &&
      ["SENSITIVE_CONTENT", "SENSITIVE_REDACTED"].includes(e.reason_code),
  );
  const incidents = terminal.filter(flagged),
    blockedBySource = new Map<string, number>();
  incidents.forEach((e) =>
    blockedBySource.set(
      e.source_type,
      (blockedBySource.get(e.source_type) ?? 0) + 1,
    ),
  );
  const sources = [...blockedBySource.entries()].sort((a, b) => b[1] - a[1]);
  const bins = Array.from({ length: 24 }, (_, i) => ({
    from: new Date(start + (i * (end - start)) / 24),
    allow: 0,
    flag: 0,
  }));
  for (const e of terminal) {
    const i = Math.min(
      23,
      Math.floor(((Date.parse(e.created_at) - start) / (end - start)) * 24),
    );
    if (bins[i]) bins[i][flagged(e) ? "flag" : "allow"]++;
  }
  const peak = Math.max(1, ...bins.map((b) => b.flag + b.allow));
  const cards = [
    {
      label: "Inspected requests",
      value: metrics?.terminal_requests,
      caption: "All scoped terminal requests",
      icon: Activity,
    },
    {
      label: "Blocked requests",
      value: metrics ? (metrics.by_decision.block ?? 0) : null,
      caption: "All terminal block decisions",
      icon: ShieldAlert,
    },
    {
      label: "DLP events",
      value: updated ? dlp.length : null,
      caption: "Sensitive-data inspection findings",
      icon: ScanLine,
    },
    {
      label: "P95 latency",
      value: ms(
        latency.length ? latency[Math.ceil(latency.length * 0.95) - 1] : null,
      ),
      caption: "Terminal processing time",
      icon: Timer,
    },
  ];
  return (
    <>
      <Head
        title="Security overview"
        sub="Inspection activity and policy outcomes across your assigned assets."
      >
        <label className="inlinefilter">
          <CalendarDays size={14} />
          <select
            aria-label="Audit time window"
            value={hours}
            onChange={(e) => period(+e.target.value)}
          >
            <option value={24}>Last 24 hours</option>
            <option value={168}>Last 7 days</option>
            <option value={720}>Last 30 days</option>
          </select>
        </label>
        <Refresh onClick={refresh} busy={loading} />
      </Head>
      <div className="sectionline">
        <h2>Operational summary</h2>
        <span>
          {updated
            ? "Updated " +
              updated.toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
              })
            : loading
              ? "Connecting to API"
              : "Awaiting data"}
        </span>
      </div>
      <div className="kpis">
        {cards.map((c) => (
          <div className="kpi" key={c.label}>
            <div>
              <span>{c.label}</span>
              <c.icon size={16} />
            </div>
            <strong>{c.value ?? "—"}</strong>
            <small>{c.caption}</small>
          </div>
        ))}
      </div>
      <div className="charts">
        <Panel
          title="Inspection activity"
          detail={
            "Terminal requests · " +
            (hours === 24 ? "hourly intervals" : "24 equal intervals")
          }
          extra={
            <div className="legend">
              <span>
                <i />
                Routine
              </span>
              <span>
                <i className="warn" />
                Flagged
              </span>
            </div>
          }
        >
          {!updated ? (
            <Busy
              label={error ? "Activity unavailable" : "Loading activity…"}
            />
          ) : (
            <div className="chartbox">
              <div className="yaxis">
                <span>{peak}</span>
                <span>0</span>
              </div>
              <div
                className="plot"
                role="img"
                aria-label={
                  terminal.length + " observed terminal requests in this window"
                }
              >
                {bins.map((b) => (
                  <div
                    className="bin"
                    key={+b.from}
                    title={
                      time(b.from.toISOString()) +
                      " · " +
                      b.allow +
                      " routine, " +
                      b.flag +
                      " flagged"
                    }
                  >
                    <i
                      className="barflag"
                      style={{ height: (b.flag / peak) * 100 + "%" }}
                    />
                    <i style={{ height: (b.allow / peak) * 100 + "%" }} />
                  </div>
                ))}
                {terminal.length === 0 && (
                  <div className="chartempty">
                    No terminal requests in this window
                  </div>
                )}
              </div>
              <div className="xaxis">
                {[0, 6, 12, 18, 23].map((i) => (
                  <span key={i}>
                    {hours === 24
                      ? bins[i].from.toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })
                      : bins[i].from.toLocaleDateString([], {
                          month: "short",
                          day: "numeric",
                        })}
                  </span>
                ))}
              </div>
            </div>
          )}
        </Panel>
        <Panel
          title="Threat distribution"
          detail="Flagged terminal decisions by source"
        >
          {sources.length ? (
            <div className="distribution">
              {sources.map(([s, n]) => (
                <div key={s}>
                  <div>
                    <span>{reasons(s)}</span>
                    <b>{n}</b>
                  </div>
                  <div className="track">
                    <i style={{ width: (n / incidents.length) * 100 + "%" }} />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <Empty
              title={updated ? "No flagged sources" : "Source data unavailable"}
            />
          )}
        </Panel>
      </div>
      <Panel
        title="Recent security incidents"
        detail="Latest blocked, redacted, review, and error outcomes."
        extra={
          <a className="link" href="#audit">
            Open audit logs <ArrowUpRight size={14} />
          </a>
        }
      >
        {incidents.length ? (
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Source</th>
                  <th>Decision</th>
                  <th>Reason</th>
                  <th>Request</th>
                </tr>
              </thead>
              <tbody>
                {incidents.slice(0, 5).map((e) => (
                  <tr key={e.id}>
                    <td>{time(e.created_at)}</td>
                    <td>{reasons(e.source_type)}</td>
                    <td>
                      <Badge value={e.decision} />
                    </td>
                    <td>{reasons(e.reason_code)}</td>
                    <td>
                      <a href={"#audit?request=" + e.request_id}>
                        <code>{e.request_id.slice(0, 10)}</code>
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title={
              updated
                ? "No incidents in this window"
                : "Incident data unavailable"
            }
          />
        )}
      </Panel>
      <div className="split">
        <Panel
          title="Policy decisions"
          detail="All terminal requests visible to your account."
        >
          <div className="decisionlist">
            {["allow", "block", "review", "redact", "error"].map((d) => (
              <div key={d}>
                <Badge value={d} />
                <strong>
                  {metrics ? (metrics.by_decision[d] ?? 0) : "Unavailable"}
                </strong>
              </div>
            ))}
          </div>
        </Panel>
        <Panel title="Enforcement outcomes" detail="Selected audit window">
          <dl className="details">
            <div>
              <dt>Unauthorized actions prevented</dt>
              <dd>{updated ? denied.length : "Unavailable"}</dd>
            </div>
            <div>
              <dt>Currently quarantined documents</dt>
              <dd>{metrics?.quarantined_documents ?? "Unavailable"}</dd>
            </div>
          </dl>
        </Panel>
      </div>
      <div className="scopefoot">
        <Database size={14} />
        Audit-based measures cover up to 1,000 recent scoped events.
      </div>
    </>
  );
}
