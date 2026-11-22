from unittest.mock import patch

import pytest

import run


def test_local_entrypoint_binds_loopback_and_trusts_only_proxy_ips(monkeypatch):
    monkeypatch.setenv("ANT_HOST", "127.0.0.1")
    monkeypatch.setenv("ANT_PORT", "8080")
    monkeypatch.setenv("ANT_RELOAD", "0")
    monkeypatch.delenv("ANT_TRUSTED_PROXIES", raising=False)
    with patch("uvicorn.run") as launch:
        run.main()
    assert launch.call_args.kwargs == {
        "host": "127.0.0.1", "port": 8080, "reload": False,
        "forwarded_allow_ips": "127.0.0.1,::1",
    }


def test_public_development_bind_is_rejected(monkeypatch):
    monkeypatch.setenv("ANT_HOST", "0.0.0.0")
    with patch("uvicorn.run") as launch, pytest.raises(SystemExit, match="Public bind"):
        run.main()
    launch.assert_not_called()


def test_wildcard_proxy_trust_is_rejected(monkeypatch):
    monkeypatch.setenv("ANT_HOST", "127.0.0.1")
    monkeypatch.setenv("ANT_TRUSTED_PROXIES", "*")
    with patch("uvicorn.run") as launch, pytest.raises(SystemExit, match="specific trusted"):
        run.main()
    launch.assert_not_called()
