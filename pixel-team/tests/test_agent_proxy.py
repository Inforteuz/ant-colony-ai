import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

from agent.proxy import Meter, make_handler


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_proxy_injects_key_limits_paths_models_and_budget():
    seen = []

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, self.headers["Authorization"]))
            body = json.dumps({"usage": {"input_tokens": 70, "output_tokens": 40}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    upstream, upstream_url = serve(Upstream)
    meter = Meter(token_budget=100, request_budget=10)
    proxy, url = serve(
        make_handler(upstream_url + "/v1", "real-key", {"claude-sonnet-5-5"}, meter)
    )
    try:
        ok = {"model": "claude-sonnet-5-5"}
        headers = {"Authorization": "Bearer agent-placeholder"}
        assert httpx.post(url + "/v1/files", json=ok).status_code == 404
        assert httpx.post(url + "/v1/messages", json={"model": "other"}).status_code == 400
        assert httpx.post(url + "/v1/messages", json=ok, headers=headers).status_code == 200
        assert seen == [("/v1/messages", "Bearer real-key")]
        assert meter.tokens == 110
        blocked = httpx.post(url + "/v1/messages", json=ok)
        assert blocked.status_code == 400 and "budget" in blocked.text
        assert len(seen) == 1
    finally:
        proxy.shutdown()
        upstream.shutdown()


def test_agent_container_gets_no_key_and_only_the_internal_network():
    from agent.sandbox import agent_command

    command = agent_command("a", "pixel-net-x", "/srv/w", "task", "claude-sonnet-5-5", 5)
    text = " ".join(command)
    assert "--network pixel-net-x" in text and "--cap-drop=ALL" in text
    assert "--read-only" in command and "--user=1000:1000" in command
    assert "ANTHROPIC_AUTH_TOKEN=sandbox-placeholder" in command
    assert "docker.sock" not in text and "--privileged" not in text
    assert [part for part in command if part.startswith("-v")] == ["-v"]


def test_agent_network_has_neither_internet_nor_host_gateway():
    from agent.sandbox import network_command

    command = network_command("n")
    assert "--internal" in command
    assert "com.docker.network.bridge.gateway_mode_ipv4=isolated" in command
