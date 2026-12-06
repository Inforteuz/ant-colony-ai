import { useMemo, useState } from "react";
import { Activity, ChevronDown } from "lucide-react";
import { Avatar } from "./Office";
import type { Studio } from "./types";

export const timestamp = (value: number) =>
  new Date(value * 1000).toLocaleTimeString("uz-UZ", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Tashkent",
  });
export const jobStatus: Record<string, string> = {
  queued: "Navbatda",
  running: "Ishlayapti",
  done: "Javob tayyor",
  paused: "Pauzada",
  failed: "Xatolik",
  cancelled: "Bekor qilingan",
};
export const stepLabels: Record<string, string> = {
  queued: "Navbatga olindi",
  context: "Loyiha konteksti tayyorlandi",
  request: "Provayderga yuborildi",
  response: "Javob olindi",
  saved: "Javob saqlandi",
  retry: "Vaqtinchalik xato, qayta uriniladi",
  failed: "So‘rov yakunlanmadi",
  clarification: "Egadan aniqlik so‘raldi",
  handoff: "Keyingi agentga topshirildi",
};
const stages: Record<string, string> = {
  message: "Chat",
  telegram_peer: "Hamkasb javobi",
  task: "Taklif",
  team_plan: "Rejalash",
  team_first: "Yechim",
  team_second: "Tekshiruv",
  team_third: "Qo‘shimcha tekshiruv",
  team_summary: "Yakuniy xulosa",
};

export default function ActivityPanel({
  data,
  compact = false,
  limit = compact ? 5 : 25,
}: {
  data: Studio;
  compact?: boolean;
  limit?: number;
}) {
  const [role, setRole] = useState("");
  const [opened, setOpened] = useState<string | null>(null);
  const steps = useMemo(() => {
    const result = new Map<string, Studio["job_steps"]>();
    for (const step of data.job_steps) {
      const items = result.get(step.job_id) || [];
      items.push(step);
      result.set(step.job_id, items);
    }
    for (const items of result.values()) items.reverse();
    return result;
  }, [data.job_steps]);
  const jobs = data.jobs
    .filter((job) => !role || job.agent_id === role)
    .slice(0, limit);
  const expanded =
    opened ?? jobs.find((job) => job.status === "running")?.id ?? jobs[0]?.id;
  return (
    <section
      className={`studio-activity ${compact ? "compact" : ""}`}
      aria-label="Agent amallari"
    >
      {!compact && (
        <div className="activity-filters" aria-label="Agent bo‘yicha filtrlash">
          <button
            aria-pressed={!role}
            onClick={() => {
              setRole("");
              setOpened(null);
            }}
          >
            Barchasi
          </button>
          {data.agents.map((agent) => (
            <button
              key={agent.id}
              aria-pressed={agent.id === role}
              onClick={() => {
                setRole(agent.id);
                setOpened(null);
              }}
            >
              <span style={{ backgroundColor: agent.color }} />
              {agent.name}
            </button>
          ))}
        </div>
      )}
      {!jobs.length && (
        <div className="studio-empty">
          <Activity size={19} /> Bu loyihada agent ishlari shu yerda ko‘rinadi.
        </div>
      )}
      {jobs.map((job) => {
        const agent = data.agents.find((a) => a.id === job.agent_id);
        const visible = expanded === job.id;
        return (
          <article className="studio-surface activity-job" key={job.id}>
            <button
              className="activity-job-head"
              aria-expanded={visible}
              onClick={() => setOpened(visible ? "" : job.id)}
            >
              {agent && (
                <span
                  className="activity-avatar"
                  style={{ backgroundColor: agent.color + "24" }}
                >
                  <Avatar agent={agent} size={24} />
                </span>
              )}
              <span className="activity-identity">
                <strong>{agent?.name || job.agent_id}</strong>
                <span>
                  {stages[job.source_kind] || job.source_kind}
                  {job.recorded_model ? " · " + job.recorded_model : ""}
                </span>
              </span>
              <span className={`run-state ${job.status}`}>
                {jobStatus[job.status] || job.status}
              </span>
              <ChevronDown className="activity-chevron" size={16} />
            </button>
            {visible && (
              <ol className="studio-steps">
                {(steps.get(job.id) || []).map((step, index) => (
                  <li key={index}>
                    <span className={`step-point step-${step.step}`} />
                    <span>{stepLabels[step.step] || step.step}</span>
                    <time>{timestamp(step.created_at)}</time>
                  </li>
                ))}
                {job.error_code && (
                  <li>
                    <span className="step-point step-failed" />
                    <code>{job.error_code}</code>
                  </li>
                )}
              </ol>
            )}
          </article>
        );
      })}
    </section>
  );
}
