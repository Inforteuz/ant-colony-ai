import { useCallback, useEffect, useState } from "react";
import {
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  Code2,
  Loader2,
  Terminal,
  XCircle,
} from "lucide-react";
import { api } from "./api";
import type { Message } from "./types";

type Action = {
  id: string;
  role: string;
  title: string;
  accepts_source: boolean;
};
type Run = {
  id: string;
  action: string;
  role: string;
  command: string;
  status: "running" | "done" | "failed" | "interrupted";
  exit_code: number | null;
  log: string;
};
type Runner = {
  name: string;
  preview: boolean;
  actions: Action[];
  runs: Run[];
};
const roles: Record<string, string> = {
  developer: "Developer",
  qa: "QA",
  devops: "DevOps",
};
const statuses = {
  running: "Bajarilmoqda",
  done: "Yakunlandi",
  failed: "Xatolik",
  interrupted: "To‘xtadi",
};
const iconByStatus = {
  running: Clock3,
  done: CheckCircle2,
  failed: XCircle,
  interrupted: XCircle,
};

export default function RunnerPanel({
  project,
  configured,
  messages,
  onAskDeveloper,
}: {
  project: string;
  configured: boolean;
  messages: Message[];
  onAskDeveloper: () => void;
}) {
  const [data, setData] = useState<Runner | null>(null);
  const [loadError, setLoadError] = useState("");
  const [runError, setRunError] = useState("");
  const [source, setSource] = useState("");
  const [pending, setPending] = useState("");
  const [openRun, setOpenRun] = useState<string | null>(null);
  const endpoint = `/api/projects/${encodeURIComponent(project)}/runner`;
  const developerHtml = messages
    .filter((message) => message.sender === "developer")
    .reverse()
    .map(
      (message) =>
        message.text.match(/```html[ \t]*\r?\n([\s\S]*?)\r?\n```/i)?.[1],
    )
    .find((html) => html && html.length <= 16_000);
  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const snapshot = await api<Runner>(endpoint, { signal });
        if (!signal?.aborted) {
          setData(snapshot);
          setLoadError("");
        }
      } catch (error) {
        if (!signal?.aborted) setLoadError((error as Error).message);
      }
    },
    [endpoint],
  );
  useEffect(() => {
    if (!configured) return;
    const controller = new AbortController();
    void refresh(controller.signal);
    const timer = window.setInterval(() => {
      if (!document.hidden) void refresh(controller.signal);
    }, 1750);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [configured, refresh]);

  const launch = async (action: Action) => {
    setPending(action.id);
    setRunError("");
    try {
      const result = await api<{ id: string }>(endpoint + "/runs", {
        method: "POST",
        body: JSON.stringify({
          action: action.id,
          request_id: crypto.randomUUID(),
          source: action.accepts_source && source.trim() ? source : null,
        }),
      });
      setOpenRun(result.id);
      await refresh();
    } catch (error) {
      setRunError((error as Error).message);
    } finally {
      setPending("");
    }
  };

  const running =
    !!pending || !!data?.runs.some((run) => run.status === "running");
  return (
    <section className="runner-view" aria-labelledby="runner-title">
      <div className="page-heading">
        <div>
          <h1 id="runner-title">Loyiha runner’i</h1>
          <p>{data?.name || "Tayyorlash, test va staging"}</p>
        </div>
        {data?.preview && (
          <a
            className="secondary-button studio-link"
            href={endpoint + "/preview"}
            target="_blank"
            rel="noreferrer"
          >
            Staging sahifasi <ArrowUpRight size={16} />
          </a>
        )}
      </div>
      {(!configured || loadError) && (
        <p className="studio-empty" role={loadError ? "status" : undefined}>
          {loadError || "Bu serverda loyiha runner’i ulanmagan."}
        </p>
      )}
      {configured && !data && !loadError && (
        <p role="status">Runner yuklanmoqda…</p>
      )}
      {data && (
        <>
          {data.actions.some((action) => action.accepts_source) && (
            <div className="runner-source studio-surface">
              <div className="section-heading">
                <h2>
                  <Code2 size={18} /> HTML manbasi
                </h2>
                <button className="text-button" onClick={onAskDeveloper}>
                  Developer’ga yozish
                </button>
              </div>
              <label className="sr-only" htmlFor="runner-source">
                HTML manbasi
              </label>
              <textarea
                id="runner-source"
                rows={5}
                maxLength={16_000}
                value={source}
                onChange={(event) => setSource(event.target.value)}
                placeholder="HTML kiriting. Bo‘sh qolsa sinov shabloni ishlatiladi."
                spellCheck={false}
              />
              {developerHtml && (
                <button
                  className="secondary-button"
                  onClick={() => setSource(developerHtml)}
                >
                  Developer javobidan olish
                </button>
              )}
            </div>
          )}
          <div className="runner-actions" aria-label="Runner amallari">
            {data.actions.map((action) => (
              <button
                className="studio-surface runner-action"
                disabled={running}
                key={action.id}
                onClick={() => void launch(action)}
              >
                <span className="runner-icon">
                  {pending === action.id ? (
                    <Loader2 size={18} className="spin" />
                  ) : (
                    <Terminal size={18} />
                  )}
                </span>
                <span>
                  <small>{roles[action.role] || action.role}</small>
                  <strong>{action.title}</strong>
                </span>
              </button>
            ))}
          </div>
          {runError && (
            <p className="form-error" role="alert">
              {runError}
            </p>
          )}
          <div className="section-heading">
            <h2>Buyruqlar tarixi</h2>
          </div>
          {!data.runs.length && (
            <p className="studio-empty">Bu loyihada hali buyruq ishlamagan.</p>
          )}
          <div className="runner-history">
            {data.runs.map((run) => {
              const Icon = iconByStatus[run.status];
              const expanded = openRun === run.id;
              return (
                <article className="studio-surface runner-run" key={run.id}>
                  <button
                    className="runner-run-head"
                    aria-expanded={expanded}
                    onClick={() => setOpenRun(expanded ? null : run.id)}
                  >
                    <span>
                      <strong>
                        {data.actions.find((action) => action.id === run.action)
                          ?.title || run.action}
                      </strong>
                      <small>{roles[run.role] || run.role}</small>
                    </span>
                    <span className={`run-state ${run.status}`}>
                      <Icon size={16} /> {statuses[run.status]}
                    </span>
                  </button>
                  {expanded && (
                    <div className="runner-output">
                      <code>{run.command}</code>
                      {run.exit_code !== null && (
                        <small>Chiqish kodi {run.exit_code}</small>
                      )}
                      {run.log && <pre>{run.log}</pre>}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
