#!/usr/bin/env python3
"""Download an arXiv paper into fixtures/papers/<slug>/ after showing its license and asking.

usage: fetch_arxiv.py <arxiv-id> [--slug <slug>]

Real papers are local test inputs and are not committed (git-excluded). Still, only CC BY and
CC0 papers are accepted, so the test set stays shareable: anything else is refused. The license
is read from the paper's abs page; you confirm before anything is downloaded.
Adds a row to fixtures/papers/INDEX.md with the layout and reason left for you to fill in.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPERS = ROOT / "fixtures" / "papers"
UA = {"User-Agent": "methodgraph-fixture-fetch/0.1"}
ID = re.compile(r"^(\d{4}\.\d{4,5}|[a-z-]+(\.[A-Z]{2})?/\d{7})(v\d+)?$")
ALLOWED = {
    "creativecommons.org/licenses/by/": "CC BY",
    "creativecommons.org/publicdomain/zero/": "CC0",
}


def parse_abs(page: str) -> tuple[str | None, str | None]:
    """Title and license URL from an arXiv abs page."""
    title = re.search(r'<meta name="citation_title" content="([^"]*)"', page)
    lic = re.search(r'class="abs-license"[^>]*>\s*<a[^>]*href="([^"]+)"', page)
    return (html.unescape(title.group(1)) if title else None), (lic.group(1) if lic else None)


def license_name(url: str | None) -> str | None:
    """"CC BY 4.0"-style name if the license allows committing the paper, else None."""
    if not url:
        return None
    for prefix, name in ALLOWED.items():
        if prefix in url:
            version = re.search(r"/(\d\.\d)/?$", url)
            return f"{name} {version.group(1)}" if version else name
    return None


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arxiv_id")
    ap.add_argument("--slug", help="folder name (default: arxiv-<id>)")
    args = ap.parse_args()
    if not ID.match(args.arxiv_id):
        sys.exit(f"not an arXiv id: {args.arxiv_id!r}")
    slug = args.slug or "arxiv-" + re.sub(r"[^a-z0-9]+", "-", args.arxiv_id.lower())
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        sys.exit(f"bad slug: {slug!r}")
    dest = PAPERS / slug / "paper.pdf"
    if dest.exists():
        sys.exit(f"{dest.relative_to(ROOT)} already exists")

    title, lic_url = parse_abs(fetch(f"https://arxiv.org/abs/{args.arxiv_id}").decode("utf-8", "replace"))
    print(f"title:   {title}")
    print(f"license: {lic_url or '(none shown: arXiv default, not redistributable)'}")
    name = license_name(lic_url)
    if not name:
        sys.exit("refused: only CC BY and CC0 papers are accepted as fixtures")
    if input(f"Download as {slug} under {name}? [y/N] ").strip().lower() != "y":
        sys.exit("cancelled")

    pdf = fetch(f"https://arxiv.org/pdf/{args.arxiv_id}")
    if not pdf.startswith(b"%PDF-"):
        sys.exit("the download is not a PDF")
    dest.parent.mkdir(parents=True)
    dest.write_bytes(pdf)
    row = f"| {slug} | {args.arxiv_id} | {title} | {name} ({lic_url}) | TODO | TODO | TODO |\n"
    with (PAPERS / "INDEX.md").open("a", encoding="utf-8") as f:
        f.write(row)
    print(f"wrote {dest.relative_to(ROOT)} ({len(pdf) // 1024} KiB) and a row in INDEX.md; fill in its TODOs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
