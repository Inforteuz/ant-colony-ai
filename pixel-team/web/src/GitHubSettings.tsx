import { useEffect, useState } from "react";
import { GitBranch } from "lucide-react";
import { api } from "./api";
import type { Studio } from "./types";

type Snapshot = {
  repository: string;
  branch: string;
  commits: { sha: string; message: string }[] | null;
  pulls: { number: number; title: string }[] | null;
  ci: { branch: string; name: string; state: string } | null;
};

export default function GitHubSettings({
  project,
  configured,
  onSaved,
}: {
  project: string;
  configured: Studio["github_repository"];
  onSaved: (message: string) => Promise<void>;
}) {
  const endpoint = `/api/projects/${encodeURIComponent(project)}/github`;
  const [repo, setRepo] = useState(configured?.repository || "");
  const [token, setToken] = useState("");
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!configured?.repository) return;
    const controller = new AbortController();
    api<Snapshot | null>(endpoint, { signal: controller.signal })
      .then(setSnapshot)
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    return () => controller.abort();
  }, [endpoint, configured?.repository]);

  return (
    <div className="settings-card">
      <header>
        <div className="provider-mark">
          <GitBranch size={23} />
        </div>
        <div>
          <h2>GitHub</h2>
          <p>Repo holati, commitlar, PR va CI natijalari</p>
        </div>
        <span className="tag">
          {configured?.repository ? "Ulangan" : "Ulanmagan"}
        </span>
      </header>
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          setError("");
          setBusy(true);
          try {
            await api(endpoint, {
              method: "PUT",
              body: JSON.stringify({ repository: repo, token }),
            });
            setToken("");
            await onSaved("GitHub repo ulandi.");
            setSnapshot(await api<Snapshot>(endpoint));
          } catch (err) {
            setError((err as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Repo{" "}
          <input
            placeholder="owner/repo"
            value={repo}
            required
            maxLength={141}
            onChange={(e) => setRepo(e.target.value)}
          />
        </label>
        <label>
          GitHub tokeni
          <input
            type="password"
            autoComplete="off"
            value={token}
            maxLength={2000}
            onChange={(e) => setToken(e.target.value)}
            placeholder={
              configured?.authenticated
                ? "Shifrlangan token saqlangan"
                : "Ochiq repo uchun bo‘sh qoldiring"
            }
          />
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <button className="primary" disabled={busy || !repo.trim()}>
          {busy ? "Tekshirilyapti…" : "Repo ulash"}
        </button>
        {snapshot && (
          <section>
            <p>
              {snapshot.repository} · {snapshot.branch}
            </p>
            {snapshot.commits?.[0] && (
              <p>
                Oxirgi commit · {snapshot.commits[0].sha} ·{" "}
                {snapshot.commits[0].message}
              </p>
            )}
            {snapshot.ci && (
              <p>
                CI · {snapshot.ci.name} · {snapshot.ci.state}
              </p>
            )}
          </section>
        )}
      </form>
    </div>
  );
}
