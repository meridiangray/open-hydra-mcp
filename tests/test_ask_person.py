"""ask_person: an agent's question for the person becomes a Review card (hydra.api.questions; lag-check LC3)."""
import asyncio
import json

import pytest

from hydra.cli import main as cli
from hydra.review import questions as Q
from hydra_mcp import core, server

SENT = "Ann Lee runs Acme Corp."


def call(name, args):
    r = asyncio.run(server.mcp.call_tool(name, args))
    if isinstance(r, (list, tuple)):                         # a success: the content blocks (and the structured result)
        content = r[0] if r and isinstance(r[0], (list, tuple)) else r
        return False, json.loads(content[0].text)
    return r.isError, json.loads(r.content[0].text)


@pytest.fixture
def archive(tmp_path):
    root = tmp_path / "case"
    cli(["init", str(root), "--name", "case", "--prefix", "c"])
    root = core.open_archive(str(root))
    P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: [v] for k, v in p.items()}}
    out = core.ingest(root, [P("person-ann", "Person", name="Ann Lee"), P("company-acme", "Company", name="Acme Corp")],
                      {"text": SENT, "title": "A note"}, "a")
    assert out["saved"], out
    return root, out["source_id"]


def test_ask_person_previews_then_asks_once(archive):
    root, sid = archive
    args = {"archive": str(root), "question": "Is Ann Lee the Ann Lee of the 1990 letter?", "records": ["person-ann"],
            "quote": SENT, "source": sid, "page": 1, "options": ["Yes", "No"], "kind": "same-name", "run": "smoke-run"}
    err, pv = call("ask_person", args)
    assert not err and pv["preview"] is True and not Q.path(root).exists()
    err, out = call("ask_person", {**args, "confirm": True})
    assert not err and out["applied"] and out["result"]["asked"] and out["result"]["status"] == "open"
    (q,) = Q.load(root)
    assert q["records"] == ["person-ann"] and q["options"] == ["Yes", "No"] and q["source"] == sid
    assert q["asked_by"]["actor"].startswith("agent:") and q["asked_by"]["run"] == "smoke-run"
    err, again = call("ask_person", {**args, "confirm": True})
    assert not err and again["result"] == {"id": q["id"], "status": "open", "asked": False} and len(Q.load(root)) == 1


def test_ask_person_refuses_an_unknown_record_as_error_why_do(archive):
    root, _ = archive
    err, body = call("ask_person", {"archive": str(root), "question": "Who is this?", "records": ["person-nobody"],
                                    "confirm": True})
    assert err and body["error"] == "invalid" and "person-nobody" in body["why"] and body["do"]
    assert not Q.path(root).exists()
