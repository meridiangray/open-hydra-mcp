"""Shared test setup: the machine cache (extracted texts, source profiles) goes to a temp folder, never the user's."""
import atexit
import os
import shutil
import tempfile

os.environ["HYDRA_CACHE_DIR"] = tempfile.mkdtemp(prefix="hydra-test-cache-")
atexit.register(shutil.rmtree, os.environ["HYDRA_CACHE_DIR"], True)


import pytest


@pytest.fixture
def code_unchanged(monkeypatch):
    """The server's "code changed after start" refusal (stale.py) off for this test: other work editing the source
    while a run is going made `task_checkout` and `save` come back refused, so the call log had no task to write to."""
    from hydra_mcp import stale
    monkeypatch.setattr(stale, "message", lambda: None)
