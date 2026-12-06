import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  MessagesSquare,
  ScanLine,
  Files,
  Workflow,
  ScrollText,
  ChartNoAxesColumn,
  PanelLeftClose,
  PanelLeftOpen,
  Bell,
  Sun,
  Moon,
  ChevronDown,
  LogOut,
  Menu,
  X,
  ShieldCheck,
  ChevronRight,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import {
  auditWindow,
  client,
  flagged,
  reasons,
  time,
  message,
  type EventRow,
  type Metrics,
  type User,
} from "./api/client";
import { Context, Brand, Notice, useLoad } from "./ui";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Assistant from "./pages/Assistant";
import Scanner from "./pages/ThreatScanner";
import Documents from "./pages/Documents";
import Actions from "./pages/Actions";
import Audit from "./pages/AuditLogs";
import Benchmarks from "./pages/Benchmarks";

const pages = [
  { id: "overview", name: "Overview", icon: LayoutDashboard, view: Dashboard },
  {
    id: "assistant",
    name: "Industrial AI Assistant",
    icon: MessagesSquare,
    view: Assistant,
  },
  { id: "scanner", name: "Threat Scanner", icon: ScanLine, view: Scanner },
  { id: "documents", name: "Documents", icon: Files, view: Documents },
  { id: "actions", name: "Workflow Actions", icon: Workflow, view: Actions },
  { id: "audit", name: "Audit Logs", icon: ScrollText, view: Audit },
  {
    id: "benchmarks",
    name: "Benchmarks",
    icon: ChartNoAxesColumn,
    view: Benchmarks,
  },
];
function App() {
  const [session, set] = useState<{ token: string; user: User } | null>(null),
    [expired, expire] = useState(false);
  const logout = useCallback((timeout = false) => {
    expire(timeout);
    set(null);
  }, []);
  return session ? (
    <Shell {...session} logout={logout} />
  ) : (
    <Login
      expired={expired}
      onLogin={(token, user) => {
        expire(false);
        set({ token, user });
      }}
    />
  );
}
function route() {
  return (
    pages.find((p) => p.id === location.hash.slice(1).split("?")[0]) ?? pages[0]
  );
}
function Shell({
  user,
  token,
  logout,
}: {
  user: User;
  token: string;
  logout: (timeout?: boolean) => void;
}) {
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  const api = useMemo(
    () =>
      client(token, () => {
        if (active.current) logout(true);
      }),
    [token, logout],
  );
  const [page, setPage] = useState(route),
    [visited, visit] = useState(() => new Set([page.id])),
    [navDir, setNavDir] = useState<"forward" | "back">("forward"),
    prevPageIdx = useRef(pages.findIndex((p) => p.id === page.id));
  const [small, collapse] = useState(
      () => localStorage.getItem("sentinel.sidebar") === "compact",
    ),
    [mobile, openMobile] = useState(false);
  const [dark, theme] = useState(
      () => localStorage.getItem("sentinel.theme") === "dark",
    ),
    [pop, popup] = useState("");
  const [metrics, setMetrics] = useState<Metrics | null>(null),
    [events, setEvents] = useState<EventRow[]>([]),
    [updated, stamp] = useState<Date | null>(null),
    [error, fail] = useState(""),
    [loading, load] = useState(true),
    [revision, rev] = useState(0);
  const readiness = useLoad(
    () =>
      pop === "health"
        ? api<Record<string, string>>("/api/health")
        : Promise.resolve(null),
    [api, pop],
  );
  const refresh = useCallback(() => rev((r) => r + 1), []);
  useEffect(() => {
    const tick = setInterval(refresh, 60000);
    return () => clearInterval(tick);
  }, [refresh]);
  useEffect(() => {
    let live = true;
    load(true);
    Promise.all([api<Metrics>("/api/metrics"), auditWindow(api)])
      .then(([m, e]) => {
        if (live) {
          setMetrics(m);
          setEvents(e);
          stamp(new Date());
          fail("");
        }
      })
      .catch((e) => {
        if (live) fail(message(e));
      })
      .finally(() => live && load(false));
    return () => {
      live = false;
    };
  }, [api, revision]);
  useEffect(() => {
    const change = () => {
      const p = route();
      const nextIdx = pages.findIndex((x) => x.id === p.id);
      setNavDir(nextIdx >= prevPageIdx.current ? "forward" : "back");
      prevPageIdx.current = nextIdx;
      setPage(p);
      visit((v) => new Set([...v, p.id]));
      openMobile(false);
      popup("");
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    document.title = page.name + " · SentinelAI";
    document.getElementById("content")?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [page]);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("sentinel.theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        popup("");
        openMobile(false);
      }
    };
    const desktop = window.matchMedia("(min-width: 831px)");
    const closeDrawer = () => {
      if (desktop.matches) openMobile(false);
    };
    desktop.addEventListener("change", closeDrawer);
    window.addEventListener("keydown", esc);
    return () => {
      desktop.removeEventListener("change", closeDrawer);
      window.removeEventListener("keydown", esc);
    };
  }, []);
  const incidents = events.filter((e) => flagged(e) && e.stage === "terminal");
  return (
    <Context.Provider
      value={{ api, user, events, metrics, updated, loading, error, refresh }}
    >
      <div
        className={
          "shell " + (small ? "compact " : "") + (mobile ? "mobile-open" : "")
        }
      >
        <a
          className="skip"
          href="#content"
          onClick={(e) => {
            e.preventDefault();
            document.getElementById("content")?.focus();
          }}
        >
          Skip to content
        </a>
        {mobile && (
          <button
            className="scrim"
            aria-label="Close navigation"
            onClick={() => openMobile(false)}
          />
        )}
        <aside className="sidebar">
          <Brand />
          <button
            className="mobileclose icon"
            aria-label="Close navigation"
            onClick={() => openMobile(false)}
          >
            <X />
          </button>
          <div className="workspace">
            <ShieldCheck size={16} />
            <span>Industrial workspace</span>
          </div>
          <nav aria-label="Main navigation">
            {pages.map((p, i) => (
              <div key={p.id}>
                {[0, 1, 5].includes(i) && (
                  <div className="navlabel">
                    {i === 0
                      ? "Workspace"
                      : i === 1
                        ? "Operations"
                        : "Reporting"}
                  </div>
                )}
                <a
                  href={"#" + p.id}
                  onClick={() => openMobile(false)}
                  className={page.id === p.id ? "active" : ""}
                  aria-current={page.id === p.id ? "page" : undefined}
                  title={p.name}
                  aria-label={p.name}
                >
                  <p.icon size={17} />
                  <span>{p.name}</span>
                </a>
              </div>
            ))}
          </nav>
          <button
            className="sidebar-toggle"
            aria-label={small ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => {
              localStorage.setItem(
                "sentinel.sidebar",
                small ? "full" : "compact",
              );
              collapse(!small);
            }}
          >
            {small ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
            <span>Collapse sidebar</span>
          </button>
        </aside>
        <div className="maincol" inert={mobile}>
          <header className="topbar">
            <button
              className="mobilemenu icon"
              aria-label="Open navigation"
              onClick={() => openMobile(true)}
            >
              <Menu />
            </button>
            <div className="crumb">
              <span>Workspace</span>
              <ChevronRight size={13} />
              <strong key={page.id}>{page.name}</strong>
            </div>
            <div className="toptools">
              <button
                aria-label="Dependency health"
                aria-expanded={pop === "health"}
                onClick={() => popup(pop === "health" ? "" : "health")}
                className={"health " + (error ? "down" : updated ? "up" : "")}
              >
                <i />
                {error
                  ? "API unavailable"
                  : updated
                    ? "API connected"
                    : "Connecting"}
              </button>
              <button
                className="icon"
                aria-label={dark ? "Use light theme" : "Use dark theme"}
                onClick={() => theme(!dark)}
              >
                {dark ? <Sun size={16} /> : <Moon size={16} />}
              </button>
              <button
                className="icon"
                aria-label="Security notifications"
                aria-expanded={pop === "alerts"}
                onClick={() => popup(pop === "alerts" ? "" : "alerts")}
              >
                <Bell size={17} />
              </button>
              <button
                className="profile"
                onClick={() => popup(pop === "profile" ? "" : "profile")}
                aria-label="User profile"
                aria-expanded={pop === "profile"}
              >
                <b>{user.username.slice(0, 2).toUpperCase()}</b>
                <span>{user.username}</span>
                <ChevronDown size={13} />
              </button>
            </div>
            {pop && (
              <>
                <button
                  className="dismiss"
                  aria-label="Dismiss menu"
                  onClick={() => popup("")}
                />
                <section className="popover">
                  {pop === "health" ? (
                    <>
                      <h3>Dependency health</h3>
                      {readiness.busy ? (
                        <p>Checking dependencies...</p>
                      ) : readiness.error ? (
                        <p>{readiness.error}</p>
                      ) : (
                        Object.entries(readiness.data ?? {}).map(
                          ([key, value]) => (
                            <p key={key}>
                              <strong>{reasons(key)}</strong> &middot; {value}
                            </p>
                          ),
                        )
                      )}
                    </>
                  ) : pop === "profile" ? (
                    <>
                      <h3>{user.username}</h3>
                      <p>
                        {reasons(user.role)} ·{" "}
                        {user.assets.join(", ") || "No assigned assets"}
                      </p>
                      <a href="#actions" onClick={() => popup("")}>
                        {user.role === "operator"
                          ? "My workflow actions"
                          : "Review workflow actions"}
                      </a>
                      <button onClick={() => logout()}>
                        <LogOut size={14} />
                        Sign out
                      </button>
                    </>
                  ) : (
                    <>
                      <h3>Security notifications</h3>
                      {error ? (
                        <p>Event feed unavailable.</p>
                      ) : !updated ? (
                        <p>Loading event feed…</p>
                      ) : incidents.length ? (
                        incidents.slice(0, 4).map((e) => (
                          <a
                            key={e.id}
                            href={"#audit?request=" + e.request_id}
                            onClick={() => popup("")}
                          >
                            <strong>{reasons(e.reason_code)}</strong>
                            <small>{time(e.created_at)}</small>
                          </a>
                        ))
                      ) : (
                        <p>
                          No flagged terminal events in the loaded audit window.
                        </p>
                      )}
                    </>
                  )}
                </section>
              </>
            )}
          </header>
          <main id="content" tabIndex={-1}>
            {error && (
              <Notice>
                {error} {updated ? "Showing the last successful snapshot." : ""}{" "}
                <button onClick={refresh}>Retry</button>
              </Notice>
            )}
            {pages
              .filter((p) => visited.has(p.id))
              .map((p) => (
                <div
                  key={p.id}
                  hidden={page.id !== p.id}
                  className={
                    page.id === p.id
                      ? `page-stage page-fx-${p.id} ${navDir === "forward" ? "page-forward" : "page-back"}`
                      : "page-stage"
                  }
                >
                  <p.view />
                </div>
              ))}
          </main>
        </div>
      </div>
    </Context.Provider>
  );
}
document.documentElement.dataset.theme =
  localStorage.getItem("sentinel.theme") === "dark" ? "dark" : "light";
createRoot(document.getElementById("root")!).render(<App />);
