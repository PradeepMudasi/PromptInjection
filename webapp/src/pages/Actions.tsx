import { useState } from "react";
import {
  type ActionRow,
  post,
  reviewer,
  message,
  reasons,
  time,
} from "../api/client";
import {
  Badge,
  Busy,
  Details,
  Empty,
  Head,
  Notice,
  Panel,
  Refresh,
  useLoad,
  useWork,
} from "../ui";
export default function Actions() {
  const { api, user, refresh, updated, events } = useWork(),
    data = useLoad(() => api<ActionRow[]>("/api/actions"), [api, updated]);
  const [busy, load] = useState(false),
    [error, fail] = useState(""),
    [outcome, setOutcome] = useState(""),
    [status, filter] = useState("");
  async function operate(a: ActionRow, op: string) {
    load(true);
    fail("");
    setOutcome("");
    try {
      const binding =
        op === "approve"
          ? {
              args_hash: a.args_hash,
              expected_asset_version: a.expected_asset_version,
            }
          : {};
      const r = await api<{ reason_code: string }>(
        "/api/actions/" + a.id + "/" + op,
        post(binding),
      );
      setOutcome(reasons(r.reason_code));
      refresh();
    } catch (e) {
      fail(message(e));
    } finally {
      data.reload();
      load(false);
    }
  }
  const denials = events.filter(
    (e) => e.stage.startsWith("action_") && e.decision === "block",
  );
  const rows = (data.data ?? []).filter((a) => !status || a.status === status);
  return (
    <>
      <Head
        title="Workflow actions"
        sub="Review proposed operations and authorize changes to simulated assets."
      >
        <Refresh busy={data.busy} onClick={data.reload} />
      </Head>
      <Panel
        title="Action register"
        detail={
          reviewer(user)
            ? "Actions within your assigned assets."
            : "Your proposed actions within assigned assets."
        }
        extra={
          <select
            aria-label="Action status"
            value={status}
            onChange={(e) => filter(e.target.value)}
          >
            <option value="">All statuses</option>
            {[
              "pending_approval",
              "approved",
              "executed",
              "denied",
              "failed",
              "expired",
            ].map((s) => (
              <option value={s} key={s}>
                {reasons(s)}
              </option>
            ))}
          </select>
        }
      >
        {error && <Notice>{error}</Notice>}
        {outcome && <p role="status">{outcome}</p>}
        {data.busy ? (
          <Busy />
        ) : data.error ? (
          <Notice>{data.error}</Notice>
        ) : !rows.length ? (
          <Empty title="No matching workflow actions">
            Assistant proposals appear here when the gateway creates an action.
          </Empty>
        ) : (
          rows.map((a) => {
            const independent =
              reviewer(user) &&
              a.requested_by !== user.id &&
              user.assets.includes(a.asset_id);
            return (
              <article key={a.id} className="actionrow">
                <div className="resulthead">
                  <h3>{reasons(a.action_name)}</h3>
                  <Badge value={a.status} />
                </div>
                <Details
                  rows={[
                    ["Asset", a.asset_id],
                    ["Requester", a.requested_by],
                    ["Parameters", <code>{a.canonical_args_json}</code>],
                    [
                      "Approval",
                      a.approved_by ??
                        (a.action_name === "request_simulated_state_change"
                          ? "Independent reviewer required"
                          : "Policy-authorized"),
                    ],
                    [
                      "Approval expires",
                      a.approval_expires_at ? time(a.approval_expires_at) : "—",
                    ],
                    [
                      "Request",
                      <a href={"#audit?request=" + a.request_id}>
                        <code>{a.request_id}</code>
                      </a>,
                    ],
                  ]}
                />
                <div className="tools">
                  {independent && a.status === "pending_approval" && (
                    <button
                      className="primary"
                      disabled={busy}
                      onClick={() => operate(a, "approve")}
                    >
                      Approve proposal
                    </button>
                  )}
                  {independent &&
                    ["pending_approval", "approved"].includes(a.status) && (
                      <button
                        disabled={busy}
                        onClick={() => operate(a, "reject")}
                      >
                        Reject
                      </button>
                    )}
                  {a.status === "approved" &&
                    (a.requested_by === user.id || independent) && (
                      <button
                        disabled={busy}
                        onClick={() => operate(a, "execute")}
                      >
                        Execute simulation
                      </button>
                    )}
                </div>
              </article>
            );
          })
        )}
      </Panel>
      <Panel
        title="Authorization denials"
        detail="Blocked action stages in the latest scoped audit events."
      >
        {denials.length ? (
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Stage</th>
                  <th>Reason</th>
                  <th>Asset</th>
                  <th>Request</th>
                </tr>
              </thead>
              <tbody>
                {denials.map((e) => (
                  <tr key={e.id}>
                    <td>{reasons(e.stage)}</td>
                    <td>{reasons(e.reason_code)}</td>
                    <td>{e.asset_id}</td>
                    <td>
                      <a href={"#audit?request=" + e.request_id}>
                        <code>{e.request_id.slice(0, 12)}</code>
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
              updated ? "No action denials observed" : "Awaiting audit data"
            }
          />
        )}
      </Panel>
    </>
  );
}
