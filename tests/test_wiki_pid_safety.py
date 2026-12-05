"""wiki_stop / wiki_serve kill only the process they started (surfaces-H4); all process lookups are mocked."""
import json
import subprocess

import pytest

from hydra_mcp import pipeline
from hydra_mcp.core import IngestError

CMD = "python -m hydra wiki X serve --port 8099"


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "STATE", tmp_path)
    killed = []
    monkeypatch.setattr(pipeline, "_kill", lambda pid: killed.append(pid))
    return killed


def _write(port, **kw):
    pipeline._state(port).write_text(json.dumps({"pid": 4242, "root": "r", "port": port, **kw}))


def test_stop_kills_matching_process(state, monkeypatch):
    _write(8099, proc_start="t1", proc_cmd=CMD)
    seen = iter([True, False])
    monkeypatch.setattr(pipeline, "_proc_info", lambda pid: {"start": "t1", "cmd": CMD})
    monkeypatch.setattr(pipeline, "_alive", lambda pid: next(seen))
    assert pipeline.wiki_stop(8099)["stopped"] is True
    assert state == [4242]


def test_stop_reused_pid_kills_nothing_and_drops_state(state, monkeypatch):
    _write(8099, proc_start="t1", proc_cmd=CMD)
    monkeypatch.setattr(pipeline, "_proc_info", lambda pid: {"start": "t2", "cmd": "apollo.exe"})
    assert pipeline.wiki_stop(8099)["stopped"] is False
    assert state == [] and not pipeline._state(8099).exists()


def test_old_state_file_needs_wiki_command_line(state, monkeypatch):
    _write(8099)
    monkeypatch.setattr(pipeline, "_proc_info", lambda pid: {"start": "t", "cmd": "apollo.exe 4242"})
    assert pipeline.wiki_stop(8099)["stopped"] is False and state == []


def test_alive_matches_exact_pid_column(monkeypatch):
    monkeypatch.setattr(pipeline.os, "name", "nt")
    out = '"app.exe","14242","Console","1","54,242 K"\n'
    monkeypatch.setattr(pipeline.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
    assert pipeline._alive(4242) is False
    assert pipeline._alive(14242) is True


def test_replace_other_refuses_non_wiki_listener(state, tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "_universe", lambda root: None)
    monkeypatch.setattr(pipeline, "_built_pages", lambda root: [])
    from hydra.universe import build as ubuild
    monkeypatch.setattr(ubuild, "pages_current", lambda root: True)
    monkeypatch.setattr(pipeline, "_get", lambda *a, **k: "x")
    monkeypatch.setattr(pipeline, "_listener", lambda port: 777)
    monkeypatch.setattr(pipeline, "_proc_info", lambda pid: {"start": "t", "cmd": "Apollo.exe --ui"})
    with pytest.raises(IngestError, match="Apollo.exe"):
        pipeline.wiki_serve(tmp_path, port=8099, replace_other=True)
    assert state == []
