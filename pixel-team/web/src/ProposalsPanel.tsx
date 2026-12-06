import { useCallback, useEffect, useState } from "react";
import { ExternalLink, GitPullRequest } from "lucide-react";
import { api } from "./api";

type Proposal = {
  id: string;
  title: string;
  files: string[];
  status: "proposed" | "publishing" | "opened" | "rejected";
  pr_url: string | null;
  error: string | null;
};
const statusLabels: Record<Proposal["status"], string> = {
  proposed: "Tasdiq kutmoqda",
  publishing: "Yuborilmoqda",
  opened: "PR ochildi",
  rejected: "Rad etildi",
};

export default function ProposalsPanel({ project }: { project: string }) {
  const [items, setItems] = useState<Proposal[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const endpoint = `/api/projects/${encodeURIComponent(project)}/proposals`;
  const refresh = useCallback(
    () =>
      api<Proposal[]>(endpoint)
        .then(setItems)
        .catch((err: Error) => setError(err.message)),
    [endpoint],
  );
  useEffect(() => {
    void refresh();
    const timer = window.setInterval(refresh, 8000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  async function decide(id: string, action: "approve" | "reject") {
    setBusy(id);
    setError("");
    try {
      await api(`/api/proposals/${id}/${action}`, { method: "POST" });
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy("");
    await refresh();
  }

  return (
    <div className="settings-card">
      <header>
        <div className="provider-mark">
          <GitPullRequest size={23} />
        </div>
        <div>
          <h2>Kod takliflari</h2>
          <p>
            Developer taklifi. Tasdiqlasangiz alohida branch va draft PR
            ochiladi, merge qilinmaydi.
          </p>
        </div>
      </header>
      {error && <p role="alert">{error}</p>}
      {!items.length && <p>Hozircha taklif yo‘q.</p>}
      {items.map((item) => (
        <div key={item.id} className="run-row">
          <strong>{item.title}</strong>
          <p>{item.files.join(", ")}</p>
          <p>{statusLabels[item.status]}</p>
          {item.error && <p role="alert">{item.error}</p>}
          {item.pr_url && (
            <a href={item.pr_url} target="_blank" rel="noreferrer noopener">
              PR’ni ochish <ExternalLink size={14} />
            </a>
          )}
          {item.status === "proposed" && (
            <div>
              <button
                disabled={busy === item.id}
                onClick={() => decide(item.id, "approve")}
              >
                Tasdiqlash va PR ochish
              </button>{" "}
              <button
                disabled={busy === item.id}
                onClick={() => decide(item.id, "reject")}
              >
                Rad etish
              </button>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
