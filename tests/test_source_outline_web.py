"""A kept web page's headings (`#` lines in its text) are what `source_outline` reads."""
from hydra.api import webtext
from hydra_mcp import outline

BODY = ("Arada said on Tuesday that it would launch three new communities in Riyadh over the next two years, as "
        "demand for family housing continues to rise across the Kingdom. ") * 2
PAGE = (f"<html><head><meta property='og:title' content='New developer Arada targets Riyadh'></head><body><main>"
        f"<h1>New developer Arada targets Riyadh</h1><p>{BODY}</p><h2>The first phase</h2><p>{BODY}</p>"
        f"<h3>Why now</h3><p>{BODY}</p><h2>Cost</h2><p>{BODY}</p></main></body></html>")


def test_source_outline_reads_the_headings_of_a_kept_page(tmp_path):
    text, _, heads = webtext.html_text(PAGE, "www.thenational.ae")
    f = tmp_path / "new-developer.txt"
    f.write_text(text, encoding="utf-8")
    got = outline.outline(f)
    assert got["from"] == "headings"
    assert [(h["level"], h["title"]) for h in got["headings"]] == [(h["level"], h["title"]) for h in heads]
    assert len(heads) == 4 and all(h["offset"] is not None for h in got["headings"])
