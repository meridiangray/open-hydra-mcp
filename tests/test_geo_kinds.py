"""The GeoLink kinds as an agent meets them: `geo_aspects` lists them, and `site` takes `kind` beside `role`, checking the
role, the shape, the date a vessel or a plane needs, and a kept source with a quote it states (rules/geo.yaml `kinds:`)."""
import json

import pytest

from hydra.api import sources as msrc
from hydra.cli import main as cli
from hydra_mcp import core, geo

P = lambda s, **p: {"schema": s, "properties": p}
QUOTE = "The Plaza Hotel stands at 768 Fifth Avenue."
AT = {"point": [-73.9743, 40.7645], "precision": "approximate", "radius": 100}


@pytest.fixture
def archive(tmp_path):
    root = tmp_path / "case"
    cli(["init", str(root), "--name", "case", "--prefix", "c"])
    root = core.open_archive(str(root))
    src = tmp_path / "a.txt"
    src.write_text(QUOTE + " Bandar bin Sultan bought Glympton Park in 1992.", encoding="utf-8")
    core.ingest(root, [P("RealEstate", name="Plaza Hotel", country="us"), P("Person", name="Bandar bin Sultan")], {"file": str(src)}, "a")
    return root


def item(root, **kw):
    sid = msrc.source_entries(root)[0]["id"]
    return {"entity": "Plaza Hotel", "kind": "office", "role": "seat", "location": AT, "sources": [sid], "notes": [QUOTE], **kw}


def test_geo_aspects_lists_the_kinds_with_their_roles_and_what_they_need(archive):
    kinds = {k["kind"]: k for k in geo.geo_aspects(archive, "Plaza Hotel")["kinds"]}
    assert kinds["plane"]["roles"] == ["takeoff", "landing", "stopover", "aboard"] and kinds["plane"]["needs"] == ["dates"]
    assert kinds["vessel"]["roles"][:2] == ["departure", "portcall"] and kinds["estate"]["archetype"] == "palace"
    assert "venue" not in kinds and "field" not in kinds


def test_site_checks_a_kind_then_writes_it(archive):
    ok = geo.site(archive, [item(archive)])
    assert not ok["errors"] and ok["geolinks"][0]["kind"] == "office"
    for bad, why in ((item(archive, role="born"), "takes Seat"), (item(archive, kind="venue"), "no kind"),
                     (item(archive, kind="plane", role="landing"), "needs a date"),
                     (item(archive, notes=["The Plaza Hotel stands on the moon."]), "word for word"),
                     ({k: v for k, v in item(archive).items() if k not in ("sources", "notes")}, "needs a kept source")):
        out = geo.site(archive, [bad])
        assert why in json.dumps(out["errors"]), why
    done = geo.site(archive, [item(archive)], confirm=True)
    assert done["written"] == 2
    links = [x for x in json.loads((archive / "collections" / "geo.json").read_text(encoding="utf-8")) if x["schema"] == "GeoLink"]
    assert links[0]["properties"]["kind"] == ["office"]
