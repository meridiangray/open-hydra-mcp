"""tools/wikidata.py — the `wikidata` tool set: linking entries to Wikidata as questions for the person
(hydra_mcp.wikidataqs), and the Wikidata flow's pass over a run's collections and its answers."""
from __future__ import annotations

from hydra_mcp import core, wikidataqs as wdq, workflows as wf
from hydra_mcp.app import _run, tool


@tool(name="wikidata_questions")
def wikidata_questions_tool(schema: str | None = None, limit: int = 5, offset: int = 0,
                            archive: str | None = None) -> dict:
    """The Wikidata questions for this archive: each entry with no Wikidata key yet (a Person, an Organization…),
    what the archive itself says about it (dates, country, posts held) and Wikidata's candidates (Q-id, label,
    description). Asks Wikidata once per entry and keeps the answer; writes no records. Put each question to the
    person; their answer goes to `wikidata_answer`. `schema` narrows to one type; page with `offset`."""
    return _run(lambda: wdq.questions(core.open_archive(archive), schema, limit, offset))


@tool(name="wikidata_answer")
def wikidata_answer_tool(entity: str, qid: str, confirm: bool = False, archive: str | None = None) -> dict:
    """The person's answer to one Wikidata question: `qid` is the candidate they confirmed, or `none`. A match pins
    the key to the entry's record and then imports the item's picture when Wikidata names one, with its licence
    and artist (no image is shown here). `none` stops the entry being asked again. A name is never proof: confirm
    only what the person confirmed. Without `confirm` it shows what it would do."""
    return _run(lambda: wdq.answer(core.open_archive(archive), entity, qid, confirm))


@tool(name="wikidata_status")
def wikidata_status_tool(archive: str | None = None) -> dict:
    """How far the archive is linked to Wikidata: its entries, how many are matched, answered "none", or open."""
    return _run(lambda: wdq.status(core.open_archive(archive)))


@tool(name="wikidata_sweep")
def wikidata_sweep_tool(collections: list[str], confirm: bool = False, archive: str | None = None) -> dict:
    """The Wikidata pass over every person, company and place of the named collections (a run's own) with no Wikidata
    key, not a sample. The preview names them and asks Wikidata nothing. With confirm=true each is searched once and
    its candidates (the one named exactly so first) become one Review question with one-click options; `asked` maps
    each to its question id and `left` says how many are unhandled. Merges and casts are `assemble`'s."""
    def go():
        from hydra.enrich import links
        from hydra_mcp.tools.core import _op
        root = core.open_archive(archive)
        ask = lambda q: (_op("ask_person", root, q, True, "wikidata") or {}).get("result") or {}
        return links.sweep(root, collections, wikidata=True, confirm=confirm, ask=ask, task=wf.current_task(root),
                           kinds=links.WIKIDATA)
    return _run(go)


@tool(name="wikidata_decide")
def wikidata_decide_tool(id: str, verdict: str | None = None, qid: str | None = None, quote: str | None = None,
                         source: str | None = None, note: str | None = None, confirm: bool = False,
                         archive: str | None = None) -> dict:
    """Answer one Wikidata question `wikidata_sweep` asked (`id`, `ask-…`), only when the task authorizes this tool
    (Answer questions on); otherwise the person answers. No `verdict`: its candidates and what the archive says.
    `accept` with `qid`: the item whose label, description and facts fit the source; its key is pinned. `reject`:
    none fits; Match is not offered again. Both need `quote` (word for word, from read_source) and `source`; the
    answer keeps the candidates' facts beside it. `leave` with `note`: the evidence is split; nothing is written.
    Previews unless confirm=true."""
    def go():
        from hydra_mcp.tools.core import _op
        root = core.open_archive(archive)
        answer = lambda args, ok: (_op("answer_question", root, args, ok, "wikidata") or {}).get("result") or {}
        return wdq.decide(root, id, verdict, qid, quote, source, note, confirm, answer)
    return _run(go)
