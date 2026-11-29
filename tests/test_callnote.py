"""The note on each call row (plan mcp-call-notes N1, N2): did, counts, refs, step, and lint after a write."""
import asyncio
import json

import pytest

from hydra.agents import tasks as htasks
from hydra_mcp import calllog, callnote, core, server

TEXT = "ACME TIMES, 3 May 2021. Kerr was appointed VP of Operations at Harbor Coop in 2019, and left in 2021."
BATCH = [
    {"schema": "Company", "properties": {"name": "Harbor Coop"}},
    {"schema": "Person", "properties": {"name": ["Rob Kerr"]}},
    {"schema": "Employment", "properties": {"employee": "Rob Kerr", "employer": "Harbor Coop",
                                            "role": "VP of Operations", "startDate": "2021", "endDate": "2019"}},
]


@pytest.fixture
def arch(tmp_path, code_unchanged):
    out = core.create_archive(str(tmp_path / "case"), name="case", confirm=True)
    return core.open_archive(out["archive"])


def _call(name, args):
    return asyncio.run(server.mcp.call_tool(name, args))


def _rows(arch, tid=calllog.UNTASKED):
    p = htasks.tasks_dir(arch) / f"{tid}.calls.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def _save(arch):
    return _call("save", {"records": BATCH, "source": {"text": TEXT, "title": "t"}, "collection": "c1",
                          "archive": str(arch)})


def test_a_write_has_did_refs_and_lint_and_a_read_has_no_lint(arch):
    _save(arch)
    _call("get_records", {"collection": "c1", "archive": str(arch)})
    save_row, read_row = _rows(arch)[-2:]
    note = save_row["note"]
    assert note["did"] == "Saved 3 records in c1" and note["counts"]["records"] == 3
    assert len(note["refs"]) == 3 and note["step"] is None
    rules_ = {x["rule"] for x in note["lint"]}
    assert "date-order" in rules_, note["lint"]
    hit = next(x for x in note["lint"] if x["rule"] == "date-order")
    assert hit["id"] in note["refs"] and "after endDate" in hit["say"]
    assert set(hit) == {"rule", "id", "say"}
    assert "lint" not in read_row["note"] and read_row["note"]["did"].startswith("Ran get records on c1")
    print("EXAMPLE ROW:", json.dumps(save_row))


def test_a_preview_writes_nothing_and_does_not_lint(arch):
    _save(arch)
    _call("amend_records", {"collection": "c1", "remove": [_rows(arch)[0]["note"]["refs"][0]], "archive": str(arch)})
    row = _rows(arch)[-1]
    assert "lint" not in row["note"] and row["note"]["did"].startswith("Ran amend records")


def test_every_tool_sets_typical_call_has_a_did(arch):
    _save(arch)
    for name, args in [("tasks", {}), ("collections", {}), ("check", {}), ("check_values", {}),
                       ("history_log", {}), ("layer_list", {}), ("open_questions", {}), ("view_config", {})]:
        _call(name, {**args, "archive": str(arch)})
    rows = _rows(arch)[1:]
    assert len(rows) == 8
    for r in rows:
        assert isinstance(r["note"]["did"], str) and r["note"]["did"], r
        assert "lint" not in r["note"], r["tool"]


def test_the_return_value_is_the_same_with_and_without_notes(arch, monkeypatch):
    _save(arch)
    with_note = _call("collections", {"archive": str(arch)})
    monkeypatch.setattr(callnote, "note", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    without = _call("collections", {"archive": str(arch)})
    assert repr(with_note) == repr(without)
    assert "note" not in _rows(arch)[-1] and _rows(arch)[-1]["ok"] is True


def test_a_tools_own_note_wins_and_refs_stop_at_twenty(arch):
    w = callnote.Watch(arch)
    own = {"note": {"did": "Did a thing", "counts": {"x": 2}, "refs": [f"r{i}" for i in range(23)]}}
    n = callnote.note("any", {}, own, None, w, "S1 Do it")
    assert n["did"] == "Did a thing" and n["counts"] == {"x": 2} and len(n["refs"]) == 20 and n["refs_more"] == 3
    assert n["step"] == "S1 Do it"


def test_a_failed_call_says_so(arch):
    n = callnote.note("save", {}, {"error": "x", "why": "y"}, {"error": "x", "why": "y"}, None, None)
    assert n["did"] == "Failed save: x"
