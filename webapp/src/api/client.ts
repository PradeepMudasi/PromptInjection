export interface User {
  id: string;
  username: string;
  role: "operator" | "supervisor" | "admin";
  assets: string[];
}
export interface Metrics {
  terminal_requests: number;
  quarantined_documents:number;
  by_decision: Record<string, number>;
}
export interface EventRow {
  id: string;
  request_id: string;
  created_at: string;
  source_type: string;
  stage: string;
  decision: string;
  reason_code: string;
  asset_id: string | null;
  actor_role: string | null;
  chunk_id: string | null;
  action_id: string | null;
  model_version: string | null;
  policy_version: string | null;
  elapsed_ms: number | null;
  score: number | null;
}
export interface ActionRow {
  id: string;
  request_id: string;
  requested_by: string;
  asset_id: string;
  action_name: string;
  canonical_args_json: string;
  args_hash: string;
  expected_asset_version: number;
  status: string;
  approved_by: string | null;
  approval_expires_at: string | null;
}
export interface Finding {
  chunk_id: string | null;
  page_number?: number | null;
  probability: number | null;
  reason_code: string;
}
export interface Scan {
  request_id: string;
  decision: string;
  reason_code: string;
  latency_ms: number;
  model_version: string;
  policy_version: string;
  findings: Finding[];
  document_id?: string | null;
  status?: string | null;
  text?: string | null;
  citations: { document_id: string; chunk_id: string }[];
  action?: { action_id: string; status: string; reason_code: string } | null;
}
export interface Doc {
  id: string;
  asset_id: string;
  sensitivity: string;
  ordinal: number;
  sanitized_text: string;
}
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public scan?: Scan,
  ) {
    super(message);
  }
}
export type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
export const post = (
  data: unknown,
  headers: Record<string, string> = {},
): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json", ...headers },
  body: JSON.stringify(data),
});
export function client(token: string, onExpired?: () => void): Api {
  return async <T>(path: string, init: RequestInit = {}) => {
    if (!path.startsWith("/api/")) throw new Error("Invalid API path.");
    const headers = new Headers(init.headers);
    if (token) headers.set("Authorization", "Bearer " + token);
    let res: Response;
    try {
      res = await fetch(path, {
        ...init,
        headers,
        cache: "no-store",
        redirect: "error",
      });
    } catch {
      throw new ApiError(
        0,
        "Cannot reach the API. Check the connection and try again.",
      );
    }
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      if (res.status === 401 && token) onExpired?.();
      const messages: Record<number, string> = {
        400: "The file or input could not be read.",
        401: "Sign-in failed. Check your credentials.",
        403: "Access denied for this role or asset.",
        404: "This record is unavailable.",
        409: "The record changed or the operation is unavailable. Refresh before retrying.",
        413: "The file exceeds the upload limit.",
        415: "Unsupported file type.",
        422: "Check the input and required fields.",
        429: "Rate limit reached. Wait before retrying.",
        503: "A required service is unavailable.",
        504: "The service timed out.",
      };
      const detail = data?.detail;
      const scan =
        detail?.request_id && Array.isArray(detail.findings)
          ? (detail as Scan)
          : undefined;
      throw new ApiError(
        res.status,
        messages[res.status] || "The request could not be completed.",
        scan,
      );
    }
    if (data === null)
      throw new ApiError(502, "The API returned an unreadable response.");
    return data as T;
  };
}
export const reasons = (s: string) => s.toLowerCase().replaceAll("_", " ");
export const pct = (n: number | null | undefined) =>
  n == null ? "—" : (n * 100).toFixed(1) + "%";
export const ms = (n: number | null | undefined) =>
  n == null
    ? "—"
    : new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(n) +
      " ms";
export const time = (s: string) =>
  new Date(s).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
export const reviewer = (u: User) =>
  u.role === "supervisor" || u.role === "admin";
export const flagged = (e: EventRow) =>
  ["review", "redact", "block", "error"].includes(e.decision);
export const severity = (e: EventRow) =>
  ["error", "block"].includes(e.decision)
    ? "High"
    : ["review", "redact"].includes(e.decision)
      ? "Medium"
      : "Informational";
export const message = (e: unknown) =>
  e instanceof ApiError ? e.message : "The operation could not be completed.";
export async function auditWindow(api: Api) {
  const records = new Map<string, EventRow>();
  for (let offset = 0; offset < 1000; offset += 200) {
    const page = await api<EventRow[]>("/api/audit?limit=200&offset=" + offset);
    page.forEach((e) => records.set(e.id, e));
    if (page.length < 200) break;
  }
  return [...records.values()];
}
