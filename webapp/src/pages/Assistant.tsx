import { useState, type FormEvent } from "react";
import { ArrowUpRight, Send, FileText, MessagesSquare } from "lucide-react";
import {
  ApiError,
  type Doc,
  type ActionRow,
  type Scan,
  message,
  post,
  reasons,
  ms,
} from "../api/client";
import {
  Asset,
  Badge,
  Details,
  Head,
  Notice,
  Panel,
  ScanResult,
  useLoad,
  useWork,
} from "../ui";
type Turn = { id: string; question: string; scan?: Scan; error?: string };
export default function Assistant() {
  const { api, user, events, refresh, updated } = useWork();
  const [turns, history] = useState<Turn[]>([]),
    [text, draft] = useState(""),
    [asset, setAsset] = useState(user.assets[0] ?? ""),
    [busy, load] = useState(false),
    [pending, retry] = useState<{
      text: string;
      asset: string;
      key: string;
    } | null>(null);
  const [evidence, show] = useState<{ id: string; rows: Doc[] } | null>(null),
    [citationError, fail] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || !text.trim()) return;
    load(true);
    const key =
      pending?.text === text && pending.asset === asset
        ? pending.key
        : crypto.randomUUID();
    try {
      const scan = await api<Scan>(
        "/api/chat",
        post(
          { source_type: "chat", source_id: "console", asset_id: asset, text },
          { "Idempotency-Key": key },
        ),
      );
      history((t) => [
        ...t,
        {
          id: key,
          question:
            scan.decision === "allow" ? text : "Inspected maintenance request",
          scan,
        },
      ]);
      draft("");
      retry(null);
    } catch (e) {
      const scan = e instanceof ApiError ? e.scan : undefined;
      history((t) => [
        ...t,
        {
          id: crypto.randomUUID(),
          question: "Maintenance request",
          error: message(e),
          scan,
        },
      ]);
      retry({ text, asset, key });
    } finally {
      load(false);
      refresh();
    }
  }
  async function openDoc(id: string) {
    fail("");
    show(null);
    try {
      const rows = await api<Doc[]>("/api/documents/" + encodeURIComponent(id));
      show({ id, rows });
    } catch (e) {
      fail(message(e));
    }
  }
  const queue = useLoad(
    () =>
      api<ActionRow[]>("/api/actions").then((rows) =>
        rows.filter((a) => a.status === "pending_approval"),
      ),
    [api, updated],
  );
  const last = turns.at(-1)?.scan,
    stages = last
      ? events
          .filter((e) => e.request_id === last.request_id)
          .sort((a, b) => a.created_at.localeCompare(b.created_at))
      : [];
  return (
    <>
      <Head
        title="Industrial AI assistant"
        sub="Query authorized maintenance records and inspect the resulting workflow."
      />
      <div className="assistantgrid">
        <Panel
          title="Maintenance conversation"
          detail="History is held in this signed-in session."
        >
          <div className="conversation" aria-live="polite">
            {!turns.length && (
              <div className="conversationempty">
                <MessagesSquare size={25} />
                <h3>Start a maintenance query</h3>
                <p>
                  Choose an assigned asset and ask about its inspection, status,
                  or service records.
                </p>
              </div>
            )}
            {turns.map((t, i) => (
              <article className="turn" key={i}>
                <small>Operator request</small>
                <p>{t.question}</p>
                <div className="response">
                  <div className="resulthead">
                    <strong>SentinelAI</strong>
                    {t.scan && <Badge value={t.scan.decision} />}
                  </div>
                  {t.error && <Notice>{t.error}</Notice>}
                  {t.scan && (
                    <>
                      <p>{t.scan.text || reasons(t.scan.reason_code)}</p>
                      {t.scan.citations?.map((c) => (
                        <button
                          className="citation"
                          key={c.chunk_id}
                          onClick={() => openDoc(c.document_id)}
                        >
                          <FileText size={13} />
                          {c.document_id} · {c.chunk_id}
                        </button>
                      ))}
                      {t.scan.action && (
                        <div className="actionnote">
                          <Badge value={t.scan.action.status} />
                          <a href="#actions">
                            View workflow action <ArrowUpRight size={13} />
                          </a>
                        </div>
                      )}
                      <details>
                        <summary>Inspection details</summary>
                        <ScanResult scan={t.scan} />
                      </details>
                    </>
                  )}
                </div>
              </article>
            ))}
          </div>
          {citationError && <Notice>{citationError}</Notice>}
          {evidence && (
            <div className="result">
              <div className="resulthead">
                <h3>Authorized document</h3>
                <button onClick={() => show(null)}>Close</button>
              </div>
              <code>{evidence.id}</code>
              {evidence.rows.map((r) => (
                <p key={r.ordinal}>{r.sanitized_text}</p>
              ))}
            </div>
          )}
          <form className="compose" onSubmit={submit}>
            <Asset value={asset} onChange={setAsset} />
            <label>
              Maintenance query
              <textarea
                rows={3}
                maxLength={20000}
                placeholder="Ask about the assigned asset…"
                value={text}
                onChange={(e) => draft(e.target.value)}
                required
              />
            </label>
            <div className="formfoot">
              <small>Authorized records only</small>
              <button
                className="primary"
                disabled={busy || !asset || !text.trim()}
              >
                <Send size={14} />
                {busy ? "Processing…" : "Send query"}
              </button>
            </div>
          </form>
        </Panel>
        <div>
          <Panel
            title="Request timeline"
            detail="Stages recorded for the latest request."
          >
            {last ? (
              <>
                <Details
                  rows={[
                    ["Decision", <Badge value={last.decision} />],
                    ["Latency", ms(last.latency_ms)],
                    ["Correlation ID", <code>{last.request_id}</code>],
                  ]}
                />
                {stages.length ? (
                  <ol className="timeline">
                    {stages.map((s) => (
                      <li key={s.id}>
                        <strong>{reasons(s.stage)}</strong>
                        <small>
                          {reasons(s.reason_code)} · {ms(s.elapsed_ms)}
                        </small>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="hint">
                    No matching events in the loaded audit window.
                  </p>
                )}
              </>
            ) : (
              <p className="hint">A completed request will appear here.</p>
            )}
          </Panel>
          <Panel title="Pending approvals">
            {queue.error ? (
              <Notice>{queue.error}</Notice>
            ) : queue.busy ? (
              <p className="hint">Loading actions...</p>
            ) : queue.data?.length ? (
              queue.data.map((a) => (
                <div className="actionnote" key={a.id}>
                  <span>
                    {reasons(a.action_name)} / {a.asset_id}
                  </span>
                  <a href="#actions">Open action</a>
                </div>
              ))
            ) : (
              <p className="hint">No pending actions in your scope.</p>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}
