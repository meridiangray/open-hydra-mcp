"""callnote.py — the note on each call row of the MCP call log (plan mcp-call-notes N1, N2).

`calllog` takes a `Watch` before a call and, after it, `note(...)`, which returns

    {did, counts, refs, step, lint}      `lint` only after a write; `refs_more` only past 20

for the row's `note` key. A tool may put its own dict `note` in its result (`did`, `counts`, `refs`): that wins;
otherwise `did` and `counts` come from the result's own keys. Whether the call wrote is read from the archive's
collection files (a record added, changed or removed), never from a list of tools, and `lint` is hydra's own
`value_check` and `rule_check` limited to the records written. The note is data for the log: it never touches
what the tool returns, and a failure here is the caller's to swallow.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from hydra.api.sources import load_records
from hydra.archive import resources
from hydra.checks import rules, values
from hydra.checks.common import View
from hydra.universe.hid import BARE, FULL

MAX_REFS = 20
MAX_LINT = 20
MAX_COUNTS = 8
MAX_LINT_IDS = 200
SKIP_COUNTS = {"offset", "next_offset", "limit", "ms", "version", "schema", "format", "n"}
TARGET_ARGS = ("collection", "source", "id", "ids", "record", "name", "query", "field", "task", "workflow", "a", "page")

_lock = threading.Lock()
_seen: dict[str, dict[str, tuple]] = {}      # archive -> {collection file: (mtime_ns, size, {record id: digest})}


def _scan(root: Path) -> dict[str, tuple]:
    """Every collection file with its records' digests; a file that has not changed since the last scan is not read again."""
    with _lock:
        old = _seen.get(str(root), {})
        out: dict[str, tuple] = {}
        for f in resources.record_files(root)[0]:
            try:
                st = f.stat()
            except OSError:
                continue
            prev = old.get(f.name)
            if prev and prev[0] == st.st_mtime_ns and prev[1] == st.st_size:
                out[f.name] = prev
                continue
            digests = {str(r["id"]): hash(json.dumps(r, sort_keys=True, ensure_ascii=False))
                       for r in load_records(f) if isinstance(r, dict) and r.get("id")}
            out[f.name] = (st.st_mtime_ns, st.st_size, digests)
        _seen[str(root)] = out
        return out


class Watch:
    """The archive's records as they stood before a call; `written()` says which the call added, changed or removed."""

    def __init__(self, root: Path):
        self.root = root
        self.before = _scan(root)

    def written(self) -> dict:
        """{"ids": [...], "removed": [...], "collections": [...], "known": set of every record id now}."""
        after = _scan(self.root)
        ids, removed, colls = [], [], []
        for name, (_, _, now) in after.items():
            was = self.before.get(name, (0, 0, {}))[2]
            changed = [i for i, d in now.items() if was.get(i) != d]
            gone = [i for i in was if i not in now]
            if changed or gone:
                colls.append(Path(name).stem)
            ids += changed
            removed += gone
        for name in self.before.keys() - after.keys():
            removed += list(self.before[name][2])
            colls.append(Path(name).stem)
        known = {i for _, _, d in after.values() for i in d}
        return {"ids": ids, "removed": removed, "collections": colls, "known": known}


# ---- the note ---------------------------------------------------------------------------------------------------

def _label(tool: str) -> str:
    return tool.replace("_", " ")


def _target(args: dict) -> str:
    for k in TARGET_ARGS:
        v = args.get(k)
        if isinstance(v, str) and 0 < len(v) <= 48:
            return v
        if isinstance(v, list) and len(v) == 1 and isinstance(v[0], str) and len(v[0]) <= 48:
            return v[0]
    return ""


def _counts(pay: dict) -> dict:
    out: dict = {}
    for k, v in pay.items():
        if k in SKIP_COUNTS or isinstance(v, bool):
            continue
        if isinstance(v, int):
            out[k] = v
        elif isinstance(v, list) and v and not isinstance(v[0], (int, float)):
            out[k] = len(v)
        if len(out) >= MAX_COUNTS:
            break
    return out


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _did(tool: str, args: dict, pay: dict, error, w: dict, counts: dict) -> str:
    if error:
        return f"Failed {_label(tool)}: {error.get('error')}"
    if w["ids"] or w["removed"]:
        verb = "Saved" if pay.get("saved") is True else "Wrote"
        parts = []
        if w["ids"]:
            parts.append(f"{verb} {_plural(len(w['ids']), 'record')}")
        if w["removed"]:
            parts.append(f"{'removed' if w['ids'] else 'Removed'} {len(w['removed'])}")
        where = " in " + ", ".join(w["collections"][:3]) if w["collections"] else ""
        return ", ".join(parts) + where
    text = f"Ran {_label(tool)}"
    target = _target(args)
    if target:
        text += f" on {target}"
    show = [f"{v} {k.replace('_', ' ')}" for k, v in counts.items()][:3]
    return text + (": " + ", ".join(show) if show else "")


def _is_h(s: str) -> bool:
    return bool(FULL.match(s) or BARE.match(s))


def _refs(sources: list, known: set) -> tuple[list, int]:
    """Record ids (that the archive holds) and H ids found in `sources`, in order, without repeats."""
    found: dict[str, None] = {}
    budget = [4000]

    def walk(v, depth=0):
        budget[0] -= 1
        if budget[0] < 0 or depth > 6:
            return
        if isinstance(v, str):
            if v in known or _is_h(v):
                found.setdefault(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x, depth + 1)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x, depth + 1)

    for s in sources:
        walk(s)
    allr = list(found)
    return allr[:MAX_REFS], max(0, len(allr) - MAX_REFS)


def lint(root: Path, ids: list[str]) -> list[dict]:
    """hydra's value and rule checks on just these records, as [{rule, id, say}]."""
    ids = ids[:MAX_LINT_IDS]
    out: list[dict] = []
    view = View(root)                                       # read once: both checks work over the same records and pages
    for run in (values.value_check, rules.rule_check):
        for f in run(root, ids, view=view).get("findings") or []:   # whatever they found, even when the pages are not current
            recs = f.get("records") or []
            out.append({"rule": f.get("rule") or f.get("check"),
                        "id": next((r for r in recs if r in ids), recs[0] if recs else f.get("entity")),
                        "say": f.get("what")})
    return out


def note(tool: str, args: dict, pay: dict | None, error, watch: Watch | None, step: str | None) -> dict:
    """The note for one finished call. `step` is "S2 Run the pass" or None."""
    pay = pay or {}
    w = watch.written() if watch else {"ids": [], "removed": [], "collections": [], "known": set()}
    own = pay.get("note") if isinstance(pay.get("note"), dict) else {}
    counts = own.get("counts") if isinstance(own.get("counts"), dict) else _counts(pay)
    if isinstance(own.get("refs"), list):
        refs, more = own["refs"][:MAX_REFS], max(0, len(own["refs"]) - MAX_REFS)
    else:
        refs, more = _refs([w["ids"], w["removed"], args, pay], w["known"] | set(w["removed"]))
    out = {"did": own.get("did") if isinstance(own.get("did"), str) else _did(tool, args, pay, error, w, counts),
           "counts": counts, "refs": refs, "step": step}
    if more:
        out["refs_more"] = more
    if w["ids"] and watch:
        out["lint"] = lint(watch.root, w["ids"])[:MAX_LINT]
    return out
