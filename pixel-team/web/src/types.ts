export type Agent = {
  id: string;
  name: string;
  role: string;
  color: string;
  description: string;
  model: string;
  persona: string;
  enabled: number;
  status: "idle" | "working" | "paused";
};
export type Task = {
  id: string;
  project_id: string;
  title: string;
  description: string;
  agent_id: string;
  status: string;
  created_at: number;
};
export type Message = {
  id: string;
  sender: string;
  text: string;
  created_at: number;
};
export type Project = { id: string; name: string };
export type Activity = {
  id: number;
  kind: string;
  text: string;
  created_at: number;
};
export type Studio = {
  agents: Agent[];
  projects: Project[];
  tasks: Task[];
  messages: Message[];
  events: Activity[];
  integrations: {
    provider: boolean;
    model: string;
    telegram: boolean;
    github: boolean;
    executor: boolean;
  };
  usage: { calls: number; tokens: number; cost: number | null };
  limits: {
    paid_calls_enabled: boolean;
    monthly_call_limit: number;
    monthly_token_limit: number;
    max_output_tokens: number;
  };
  runtime: {
    environment: string;
    public_url: string;
    server_host: string;
    server_ip: string;
  };
  jobs: {
    id: string;
    agent_id: string;
    status: string;
    error_code: string | null;
  }[];
  version: string;
};
