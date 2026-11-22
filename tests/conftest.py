"""Never use the owner's workspaces, provider keys or network in offline tests."""
import atexit
import os
import socket
import tempfile

import pytest

_root = tempfile.TemporaryDirectory(prefix="ant-tests-")
atexit.register(_root.cleanup)
os.environ["ANT_DATA_DIR"] = _root.name + "/data"
os.environ["ANT_WORKSPACE_DIR"] = _root.name + "/scratch"
os.environ["PROJECTS_BASE_DIR"] = _root.name + "/projects"
os.environ["ANT_ADMIN_PASSWORD_HASH"] = ""
os.environ["APP_ENV"] = "development"
os.environ["APP_PUBLIC_URL"] = ""


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Offline tests must not connect to external services")
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
