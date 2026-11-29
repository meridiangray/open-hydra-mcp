"""The Wikidata flow's tools (`wikidata_sweep`, `wikidata_decide`: accept, reject, leave, each with its basis) and the
Assemble tool (`assemble`: preview, confirm, consolidate refused). Wikidata is faked: no network."""
import socket

import pytest

from hydra.cli import main as cli
from hydra.review import questions as Q
from hydra_mcp import core, toolsets
from hydra_mcp.tools import enrich as te, wikidata as tw

P = lambda s, **p: {"schema": s, "properties": p}
HITS = {"Bo Grant": [{"qid": "Q1", "label": "Bo Grant", "description": "American rancher (1880-1931)"},
                     {"qid": "Q2", "label": "Bo Grant", "description": "Texas politician (1950-2010)"}],
        "Ann Lee": [{"qid": "Q7", "label": "Ann Lee", "description": "religious leader (1736-1784)"}],
        "Cy Hart": [{"qid": "Q8", "label": "Cy Hart", "description": "American banker"},
                    {"qid": "Q9", "label": "Cy Hart", "description": "American lawyer"}]}
TEXT = ("Bo Grant was born in Texas in 1950 and sat in the state senate. Ann Lee, a nurse born in 1961, led the meeting. "
        "Cy Hart worked for a firm in Boston.")


@pytest.fixture
def archive(tmp_path, monkeypatch):
    from hydra.enrich import suggest
    monkeypatch.setattr(suggest, "places_for", lambda root, text, countries: [])
    monkeypatch.setitem(suggest.SOURCES, "wikidata.search",
                        lambda page, req: {"query": page["title"], "hits": HITS.get(page["title"], [])})
    real = socket.socket.connect

    def refuse(self, addr, *a, **k):            # Wikidata is faked; only loopback is allowed
        if isinstance(addr, tuple) and str(addr[0]) not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"network used: {addr}")
        return real(self, addr, *a, **k)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    root = tmp_path / "case"
    cli(["init", str(root), "--name", "case", "--prefix", "c"])
    root = core.open_archive(str(root))
    src = tmp_path / "a.txt"
    src.write_text(TEXT, encoding="utf-8")
    out = core.ingest(root, [P("Person", name="Bo Grant", birthDate="1950"), P("Person", name="Ann Lee", birthDate="1961"),
                             P("Person", name="Cy Hart")], {"file": str(src)}, "a")
    assert out["saved"], out
    assert cli(["universe", str(root), "build"]) == 0
    return root


def source_id(root):
    from hydra.api import sources as hsources
    return next(e["id"] for e in hsources.source_entries(root) if (hsources.text_of(root, e["id"]) or "").startswith("Bo Grant"))


def asked(root):
    a = str(root)
    assert tw.wikidata_sweep_tool(collections=["a"], archive=a)["to_match"] == 3        # the preview asks Wikidata nothing
    out = tw.wikidata_sweep_tool(collections=["a"], confirm=True, archive=a)
    assert out["counts"]["asked"] == 3 and out["left"] == 0 and not out["applied"]
    return {Q.find(root, i)["question"]: i for i in out["asked"].values()}


def by_name(qs, name):
    return next(i for q, i in qs.items() if name in q)


def test_the_tools_sit_in_their_sets():
    assert toolsets.TOOL_SET["wikidata_sweep"] == toolsets.TOOL_SET["wikidata_decide"] == "wikidata"
    assert toolsets.TOOL_SET["assemble"] == "enrich"


def test_accept_pins_the_fitting_candidate_with_its_basis(archive):
    a, qs, sid = str(archive), asked(archive), source_id(archive)
    qid = by_name(qs, "Bo Grant")
    shown = tw.wikidata_decide_tool(id=qid, archive=a)
    assert [c["qid"] for c in shown["candidates"]] == ["Q1", "Q2"] and shown["archive_says"]["birthDate"] == ["1950"]
    quote = "Bo Grant was born in Texas in 1950 and sat in the state senate."
    pv = tw.wikidata_decide_tool(id=qid, verdict="accept", qid="Q2", quote=quote, source=sid, archive=a)
    assert pv["would"]["answer"]["choice"].startswith("Bo Grant (Q2)") and Q.status(Q.find(archive, qid)) == "open"
    with pytest.raises(Exception, match="word for word"):
        tw.wikidata_decide_tool(id=qid, verdict="accept", qid="Q2", quote="Bo Grant was a senator for life.", source=sid,
                                confirm=True, archive=a)
    done = tw.wikidata_decide_tool(id=qid, verdict="accept", qid="Q2", quote=quote, source=sid, confirm=True, archive=a)
    q = Q.find(archive, qid)
    assert Q.status(q) == "answered" and "Texas politician (1950-2010)" in q["answer"]["text"] and quote in q["answer"]["text"]
    assert done["answer"]["did"] and "error" not in done["answer"]["did"]            # the card's own pin ran
    assert core.resolve_entity(archive, "wikidata:Q2")


def test_reject_answers_none_and_stops_the_match(archive):
    from hydra.enrich import suggest
    a, qs, sid = str(archive), asked(archive), source_id(archive)
    qid = by_name(qs, "Ann Lee")
    done = tw.wikidata_decide_tool(id=qid, verdict="reject", quote="Ann Lee, a nurse born in 1961, led the meeting.",
                                   source=sid, confirm=True, archive=a)
    q = Q.find(archive, qid)
    assert q["answer"]["choice"] == "None of these" and "religious leader (1736-1784)" in q["answer"]["text"]
    body = core.resolve_entity(archive, "Ann Lee").body
    assert "wkf" in suggest.dismissed(archive, body) and done["verdict"] == "reject"
    with pytest.raises(Exception, match="answered already"):
        tw.wikidata_decide_tool(id=qid, archive=a)


def test_leave_writes_nothing(archive):
    a, qs = str(archive), asked(archive)
    qid = by_name(qs, "Cy Hart")
    with pytest.raises(Exception, match="note"):
        tw.wikidata_decide_tool(id=qid, verdict="leave", archive=a)
    out = tw.wikidata_decide_tool(id=qid, verdict="leave", note="the source says only that he worked in Boston",
                                  confirm=True, archive=a)
    assert out["left"] and Q.status(Q.find(archive, qid)) == "open"


def test_assemble_previews_and_refuses_consolidate(archive):
    a = str(archive)
    pv = te.assemble(collections=["a"], archive=a)
    assert pv["preview"] and pv["said"][0].startswith("Merges and links: ")
    assert pv["counted"]["records"] == 3 and pv["counted"]["untied"] == 3
    with pytest.raises(Exception, match="consolidate is not"):
        te.assemble(collections=["a"], consolidate=True, archive=a)


def test_answer_takes_an_ask_question_on_the_review_path_and_checks_the_quote(archive):
    from hydra_mcp.tools import core as tc
    a, sid = str(archive), source_id(archive)
    qid = tc.ask_person_tool(question="Is Bo Grant the senator?", records=[], options=["Yes", "No"], kind="same-name",
                             confirm=True, archive=a)["result"]["id"]
    quote = "Bo Grant was born in Texas in 1950 and sat in the state senate."
    pv = te.answer(id=qid, choice="Yes", quote=quote, source=sid, archive=a)           # a preview writes nothing
    assert qid == pv["id"] and Q.status(Q.find(archive, qid)) == "open" and quote in pv["would"]["answer"]["text"]
    with pytest.raises(Exception, match="quote"):
        te.answer(id=qid, choice="Yes", quote="Bo Grant sat in the Senate of Mars.", source=sid, archive=a)
    with pytest.raises(Exception, match="quote"):
        te.answer(id=qid, choice="Yes", archive=a)                                      # no quote: no answer
    with pytest.raises(Exception, match="not one of"):
        te.answer(id=qid, choice="Maybe", quote=quote, source=sid, confirm=True, archive=a)
    te.answer(id=qid, choice="No", quote=quote, source=sid, confirm=True, archive=a)
    q = Q.find(archive, qid)
    assert Q.status(q) == "answered" and q["answer"]["choice"] == "No" and quote in q["answer"]["text"]


def test_merge_and_ref_answers_check_the_quote_word_for_word(archive):
    a, sid = str(archive), source_id(archive)
    for qid in ("mrg-0123456789abcdef", "ref-0123456789abcdef"):
        with pytest.raises(Exception, match="quote"):
            te.answer(id=qid, choice="confirm", quote="Bo Grant sat in the Senate of Mars.", source=sid, confirm=True, archive=a)
        with pytest.raises(Exception, match="quote"):
            te.answer(id=qid, choice="confirm", quote="Bo Grant was born in Texas in 1950", archive=a)       # no source


def test_a_source_note_is_read_and_saved_through_the_tools(archive, monkeypatch):
    from hydra_mcp.tools import core as tc
    a, sid = str(archive), source_id(archive)
    assert tc.source_note(source=sid, archive=a) == {"source": sid, "text": "", "chars": 0}
    note = "## Who is who\n- **Bo Grant** (c-1): a senator. Short forms: \"Mr. Grant\" (p. 1).\n## Pages covered\n1"
    pv = tc.save_source_note(source=sid, text=note, archive=a)                       # a preview writes nothing
    assert pv["entities"] == 1 and "confirm=true" in pv["next"] and tc.source_note(source=sid, archive=a)["chars"] == 0
    assert tc.save_source_note(source=sid, text=note, confirm=True, archive=a)["saved"] is True
    assert "Mr. Grant" in tc.source_note(source=sid, archive=a)["text"]
    with pytest.raises(Exception, match="Bo Grant"):                                  # an earlier line may not be dropped
        tc.save_source_note(source=sid, text="## Who is who\n- **Ann Lee**: nurse.", confirm=True, archive=a)
    assert toolsets.TOOL_SET["source_note"] == toolsets.TOOL_SET["save_source_note"] == "core"
    monkeypatch.setattr(core, "READ_LIMIT", 40)                                       # one setting for every read
    got = tc.read_source(source=sid, archive=a)
    assert len(got["text"]) == 40 and got["next_offset"] == 40
