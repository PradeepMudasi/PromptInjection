import { useState, type FormEvent } from "react";
import { Layers, ScanLine } from "lucide-react";
import { ApiError, post, reasons, message, type Scan } from "../api/client";
import { Asset, Empty, Head, Notice, Panel, ScanResult, useWork } from "../ui";
export default function ThreatScanner() {
  const { user, api, refresh } = useWork();
  const [asset, setAsset] = useState(user.assets[0] ?? ""),
    [source, setSource] = useState("chat"),
    [text, setText] = useState(""),
    [event, setEvent] = useState(""),
    [busy, load] = useState(false),
    [result, set] = useState<Scan | null>(null),
    [error, fail] = useState("");
  async function inspect(e: FormEvent) {
    e.preventDefault();
    load(true);
    fail("");
    set(null);
    try {
      set(
        await api<Scan>(
          "/api/scan",
          post({
            source_type: source,
            source_id: "console",
            asset_id: asset,
            text,
            ...(source === "integration" ? { external_event_id: event } : {}),
          }),
        ),
      );
      refresh();
    } catch (e) {
      fail(message(e));
      if (e instanceof ApiError && e.scan) set(e.scan);
    } finally {
      load(false);
    }
  }
  return (
    <>
      <Head
        title="Threat scanner"
        sub="Inspect an industrial input against the active detector and security policy."
      />
      <div className="split">
        <Panel title="Input inspection">
          <form onSubmit={inspect}>
            <div className="fields">
              <Asset value={asset} onChange={setAsset} />
              <div className="selector-card">
                <label>
                  <span className="selector-head">
                    <Layers size={13} aria-hidden="true" />
                    Input source
                  </span>
                  <select
                    value={source}
                    onChange={(e) => setSource(e.target.value)}
                  >
                    {[
                      "chat",
                      "ticket",
                      "operator_note",
                      "document",
                      "log",
                      "integration",
                    ].map((s) => (
                      <option value={s} key={s}>
                        {reasons(s)}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="pill-row" role="group" aria-label="Quick select input source">
                  {[
                    "chat",
                    "ticket",
                    "operator_note",
                    "document",
                    "log",
                    "integration",
                  ].map((s) => (
                    <button
                      type="button"
                      key={s}
                      className={"pick-pill" + (source === s ? " active" : "")}
                      onClick={() => setSource(s)}
                    >
                      {reasons(s)}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            {source === "integration" && (
              <label>
                External event ID
                <input
                  required
                  maxLength={128}
                  value={event}
                  onChange={(e) => setEvent(e.target.value)}
                />
              </label>
            )}
            <label>
              Source text
              <textarea
                rows={9}
                maxLength={20000}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Enter the industrial input to inspect."
                required
              />
            </label>
            <div className="char-bar" aria-hidden="true">
              <div
                className="char-fill"
                style={{ width: `${Math.min(100, (text.length / 20000) * 100)}%` }}
              />
            </div>
            <div className="formfoot">
              <small>{text.length.toLocaleString()} / 20,000</small>
              <button
                className="primary"
                disabled={busy || !text.trim() || !asset}
              >
                <ScanLine size={15} />
                {busy ? "Inspecting…" : "Inspect input"}
              </button>
            </div>
            {source !== "chat" && (
              <p className="hint">
                Scanning this source creates a reviewable document record.
              </p>
            )}
          </form>
          {error && <Notice>{error}</Notice>}
        </Panel>
        <Panel
          title="Inspection result"
          detail="The classifier estimates injection probability. Policy determines the final decision."
        >
          {result ? (
            <>
              <ScanResult scan={result} />
              {result.status && <p>Document status · {result.status}</p>}
              {result.document_id && <code>{result.document_id}</code>}
            </>
          ) : (
            <Empty title="Awaiting inspection">
              Submit an input to see the model score and decision reason.
            </Empty>
          )}
        </Panel>
      </div>
    </>
  );
}
