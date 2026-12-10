"""scripts/fixtures/fetch_arxiv.py: license detection (offline; rule 11 keeps non-CC-BY papers out)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("fetch_arxiv", ROOT / "scripts/fixtures/fetch_arxiv.py")
assert _spec and _spec.loader
fetch_arxiv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fetch_arxiv)

ABS = """<html><head><meta name="citation_title" content="Attention Is &amp; All"/></head><body>
<div class="abs-license"><a href="http://creativecommons.org/licenses/by/4.0/" title="Rights to this article"
 class="has_license"><img alt="license icon" src="x.png"/><span>view license</span></a></div></body></html>"""


def test_reads_title_and_license() -> None:
    assert fetch_arxiv.parse_abs(ABS) == ("Attention Is & All", "http://creativecommons.org/licenses/by/4.0/")
    assert fetch_arxiv.parse_abs("<html></html>") == (None, None)


def test_only_cc_by_and_cc0_are_allowed() -> None:
    name = fetch_arxiv.license_name
    assert name("http://creativecommons.org/licenses/by/4.0/") == "CC BY 4.0"
    assert name("http://creativecommons.org/publicdomain/zero/1.0/") == "CC0 1.0"
    for refused in [
        None,
        "http://arxiv.org/licenses/nonexclusive-distrib/1.0/",
        "http://creativecommons.org/licenses/by-sa/4.0/",
        "http://creativecommons.org/licenses/by-nc-sa/4.0/",
        "http://creativecommons.org/licenses/by-nc-nd/4.0/",
    ]:
        assert name(refused) is None, refused


def test_arxiv_ids() -> None:
    assert all(fetch_arxiv.ID.match(i) for i in ["2005.11401", "1706.03762v7", "cs.LG/0101001", "hep-th/9901001"])
    assert not any(fetch_arxiv.ID.match(i) for i in ["2005.11401; rm -rf /", "../x", "abc"])
