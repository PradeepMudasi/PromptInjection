import { useState, type FormEvent } from "react";
import { Upload, FileText } from "lucide-react";
import {
  ApiError,
  type Scan,
  type Doc,
  reviewer,
  message,
  post,
} from "../api/client";
import {
  Asset,
  Badge,
  Busy,
  Empty,
  Head,
  Notice,
  Panel,
  Refresh,
  ScanResult,
  useWork,
  useLoad,
} from "../ui";
export default function Documents() {
  const { api, user, refresh } = useWork();
  const [asset, setAsset] = useState(user.assets[0] ?? ""),
    [file, pick] = useState<File | null>(null),
    [scan, setScan] = useState<Scan | null>(null),
    [err, fail] = useState(""),
    [busy, load] = useState(false),
    [id, setId] = useState(""),
    [reviewErr, reviewFail] = useState("");
  const docs = useLoad(
    () => api<Doc[]>("/api/documents?asset_id=" + encodeURIComponent(asset)),
    [api, asset],
  );
  const queue = useLoad(
    () =>
      reviewer(user) && asset
        ? api<{ id: string; status: string }[]>(
            "/api/documents/review-queue?asset_id=" + encodeURIComponent(asset),
          )
        : Promise.resolve([]),
    [api, user, asset],
  );
  const library = new Map<string, Doc[]>();
  for (const row of docs.data ?? []) {
    if (!library.has(row.id)) library.set(row.id, []);
    library.get(row.id)!.push(row);
  }
  async function upload(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    fail("");
    reviewFail("");
    setScan(null);
    const ext = file.name.split(".").pop()?.toLowerCase() ?? "",
      media: Record<string, string> = {
        pdf: "application/pdf",
        txt: "text/plain",
        json: "application/json",
      };
    if (!media[ext] || file.size === 0 || file.size > 2 * 1024 * 1024) {
      fail("Choose a nonempty PDF, TXT, or JSON file up to 2 MiB.");
      return;
    }
    load(true);
    try {
      const result = await api<Scan>(
        "/api/documents/scan?" +
          new URLSearchParams({ asset_id: asset, source_id: "console-upload" }),
        { method: "POST", headers: { "Content-Type": media[ext] }, body: file },
      );
      setScan(result);
      setId(result.document_id ?? "");
      refresh();
      docs.reload();
      queue.reload();
    } catch (e) {
      fail(message(e));
      if (e instanceof ApiError && e.scan) setScan(e.scan);
    } finally {
      load(false);
    }
  }
  async function review(disposition: "approve" | "reject") {
    load(true);
    reviewFail("");
    try {
      const result = await api<Scan>(
        "/api/documents/" + encodeURIComponent(id.trim()) + "/review",
        post({ disposition }),
      );
      setScan(result);
      docs.reload();
      queue.reload();
      refresh();
    } catch (e) {
      reviewFail(message(e));
    } finally {
      load(false);
    }
  }
  return (
    <>
      <Head
        title="Documents"
        sub="Inspect uploads, review dispositions, and read authorized source records."
      />
      <div className="split">
        <Panel
          title="Document scanner"
          detail="PDF, plain text, or JSON · Maximum 2 MiB"
        >
          <form onSubmit={upload}>
            <Asset value={asset} onChange={setAsset} />
            <label className="filebox">
              <Upload size={21} />
              <strong>Choose a document</strong>
              <input
                aria-label="Choose a document"
                type="file"
                accept=".pdf,.txt,.json"
                onChange={(e) => pick(e.target.files?.[0] ?? null)}
              />
            </label>
            <button className="primary" disabled={busy || !file || !asset}>
              <FileText size={15} />
              Scan document
            </button>
          </form>
          {busy && (
            <div role="status">
              <progress aria-label="Processing document" /> Processing…
            </div>
          )}
          {err && <Notice>{err}</Notice>}
        </Panel>
        <Panel title="Document inspection">
          {scan ? (
            <>
              <div className="resulthead">
                <Badge value={scan.status ?? scan.decision} />
                <code>{scan.document_id}</code>
              </div>
              <ScanResult scan={scan} />
              <p className="hint">
                The scan API returns finding locations and reasons. Suspicious
                excerpts are withheld.
              </p>
            </>
          ) : (
            <Empty title="No document inspected">
              Findings include chunk IDs and PDF page numbers when available.
            </Empty>
          )}
        </Panel>
      </div>
      {reviewer(user) && (
        <Panel
          title="Review a document"
          detail="Select a recent record for this asset or enter a document ID from a scan receipt."
        >
          {queue.busy ? (
            <Busy />
          ) : queue.error ? (
            <Notice>{queue.error}</Notice>
          ) : (
            <label>
              Review queue (latest 100)
              <select
                value={queue.data?.some((r) => r.id === id) ? id : ""}
                onChange={(e) => setId(e.target.value)}
              >
                <option value="">Select a record</option>
                {queue.data?.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.status} / {r.id}
                  </option>
                ))}
              </select>
            </label>
          )}
          <form onSubmit={(e) => e.preventDefault()}>
            <label>
              Document ID
              <input
                value={id}
                maxLength={128}
                onChange={(e) => setId(e.target.value)}
              />
            </label>
            <div className="tools">
              <button
                type="button"
                disabled={
                  !id.trim() ||
                  busy ||
                  (scan?.document_id === id && scan.status !== "pending")
                }
                onClick={() => review("approve")}
              >
                Approve document
              </button>
              <button
                type="button"
                disabled={
                  !id.trim() ||
                  busy ||
                  (scan?.document_id === id &&
                    !["pending", "quarantined"].includes(scan.status ?? ""))
                }
                onClick={() => review("reject")}
              >
                Reject document
              </button>
            </div>
          </form>
          {reviewErr && <Notice>{reviewErr}</Notice>}
        </Panel>
      )}
      <Panel
        title="Authorized documents"
        detail={"Approved records for " + (asset || "your scope")}
        extra={<Refresh onClick={docs.reload} busy={docs.busy} />}
      >
        {docs.busy ? (
          <Busy />
        ) : docs.error ? (
          <Notice>{docs.error}</Notice>
        ) : library.size ? (
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Document / sanitized text</th>
                  <th>Classification</th>
                  <th>Chunks</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {[...library].map(([key, rows]) => (
                  <tr key={key}>
                    <td>
                      <details>
                        <summary>{key}</summary>
                        {rows.map((r) => (
                          <p key={r.ordinal}>{r.sanitized_text}</p>
                        ))}
                      </details>
                    </td>
                    <td>{rows[0].sensitivity}</td>
                    <td>{rows.length}</td>
                    <td>
                      <Badge value="approved" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No approved documents" />
        )}
      </Panel>
    </>
  );
}
