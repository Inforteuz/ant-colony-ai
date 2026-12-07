"""Run one coding task in a throwaway container that can reach only the key proxy.

Run on the host by an operator account with Docker access. The repository is
prepared by the host and mounted at /work; no GitHub token enters the container.
"""

import argparse
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

HARDENING = (
    "--read-only",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
)
AGENT_IMAGE = "pixel-agent"
PROXY_IMAGE = "pixel-agent-proxy"


def network_command(name):
    # "internal" alone still lets a container reach services on the host through the
    # bridge gateway; "isolated" gives the host no address on this network at all.
    return [
        "docker", "network", "create", "--internal",
        "-o", "com.docker.network.bridge.gateway_mode_ipv4=isolated",
        name,
    ]  # fmt: skip


def proxy_command(name, model, token_budget):
    return [
        "docker", "create", "-i", "--name", name, "--network", "bridge",
        *HARDENING, "--memory=128m", "--pids-limit=64",
        "-e", f"TOKEN_BUDGET={token_budget}",
        "-e", f"MODELS={model} claude-haiku-5-5",
        PROXY_IMAGE,
    ]  # fmt: skip


def agent_command(name, network, workdir, prompt, model, max_turns):
    return [
        "docker", "run", "--rm", "--name", name, "--network", network,
        *HARDENING, "--user=1000:1000",
        "--memory=1500m", "--cpus=1.5", "--pids-limit=256",
        "--tmpfs=/tmp:rw,exec,size=256m,mode=1777",
        "-v", f"{workdir}:/work", "-w", "/work",
        "-e", "HOME=/tmp",
        "-e", "ANTHROPIC_BASE_URL=http://keyproxy:8080",
        "-e", "ANTHROPIC_AUTH_TOKEN=sandbox-placeholder",
        "-e", f"ANTHROPIC_MODEL={model}",
        "-e", "ANTHROPIC_DEFAULT_HAIKU_MODEL=claude-haiku-5-5",
        "-e", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1",
        AGENT_IMAGE,
        "claude", "-p", prompt,
        "--output-format", "json",
        "--max-turns", str(max_turns),
        "--permission-mode", "acceptEdits",
        "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash",
    ]  # fmt: skip


def docker(*args, check=True):
    return subprocess.run(["docker", *args], check=check, capture_output=True, text=True)


def run_task(
    workdir,
    prompt,
    key,
    *,
    model="claude-sonnet-5-5",
    token_budget=600_000,
    max_turns=30,
    timeout=900,
):
    run_id = uuid.uuid4().hex[:10]
    network, proxy, agent = (f"pixel-{kind}-{run_id}" for kind in ("net", "proxy", "agent"))
    keeper = None
    subprocess.run(network_command(network), check=True, capture_output=True)
    try:
        subprocess.run(
            proxy_command(proxy, model, token_budget), check=True, capture_output=True
        )
        docker("network", "connect", "--alias", "keyproxy", network, proxy)
        keeper = subprocess.Popen(
            ["docker", "start", "-ai", proxy],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        keeper.stdin.write(key + "\n")
        keeper.stdin.flush()
        time.sleep(2)
        try:
            done = subprocess.run(
                agent_command(agent, network, workdir, prompt, model, max_turns),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            code, output, error = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired:
            code, output, error = -1, "", "vaqt chegarasi tugadi"
    finally:
        docker("rm", "-f", agent, check=False)
        docker("rm", "-f", proxy, check=False)
        meter = ""
        if keeper:
            meter, _ = keeper.communicate(timeout=20)
        docker("network", "rm", network, check=False)
    usage = {"requests": 0, "tokens": 0}
    for line in meter.splitlines():
        try:
            usage = json.loads(line)
        except ValueError:
            continue
    try:
        report = json.loads(output)
    except ValueError:
        report = {"result": output[-2000:]}
    return {
        "exit_code": code,
        "result": str(report.get("result", ""))[:4000],
        "error": error[-1000:],
        **usage,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workdir", type=Path)
    parser.add_argument("prompt")
    parser.add_argument("--model", default="claude-sonnet-5-5")
    args = parser.parse_args()
    key = sys.stdin.readline().strip()
    print(
        json.dumps(
            run_task(args.workdir.resolve(), args.prompt, key, model=args.model),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
