#!/usr/bin/env python3
"""Bibliography verification harness for the Phase III report.

Reads docs/phase3/Myreferences.bib and Phase3_Project_Report.tex, works out
which entries are actually cited, and queries the authoritative record for
each one:

  * arXiv entries  -> arXiv Atom API by id (title + author list must match)
  * venue entries  -> OpenAlex + Semantic Scholar title search (venue/year/authors)
  * DOI entries    -> doi.org content negotiation (CSL JSON)
  * web/misc       -> HTTP fetch of the cited URL (status + <title>)

DBLP is deliberately not used: dblp.org sits behind Anubis bot protection and
returns an interstitial page to programmatic clients, so its "API" cannot be
relied on for a reproducible check. OpenAlex indexes the same proceedings
metadata and answers without a challenge.

It does not edit anything. It writes a raw findings JSON that a human
adjudicates into confirmed / corrected / unverifiable.

Usage:
    python scripts/phase3_bib_verify.py --out docs/phase3/evidence/bib_lookups.json
"""

from __future__ import annotations

import argparse
import html
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:  # prefer certifi's bundle; some Windows Pythons ship an empty store
    import certifi

    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # pragma: no cover
    SSL_CTX = ssl.create_default_context()

REPO = Path(__file__).resolve().parents[1]
BIB = REPO / "docs" / "phase3" / "Myreferences.bib"
TEX = REPO / "docs" / "phase3" / "Phase3_Project_Report.tex"

UA = "quorum-bib-verify/1.0 (mailto:gen.girish@gmail.com)"
PAUSE = 3.0  # arXiv asks for ~3s between programmatic requests; be polite elsewhere too


# ---------------------------------------------------------------- fetching


def fetch(url: str, accept: str | None = None, timeout: int = 30) -> tuple[int, str]:
    """GET a URL, following redirects. Returns (status, body). Never raises."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    if accept:
        req.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception as exc:
        return 0, f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------- bib parsing


ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,(.*?)\n\}", re.S)


def strip_tex(value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    value = value.replace("\\&", "&").replace("---", "-")
    value = re.sub(r"\\[a-zA-Z]+\s*", "", value)
    return value.replace("{", "").replace("}", "").strip()


def parse_bib(text: str) -> list[dict]:
    entries = []
    for kind, key, body in ENTRY_RE.findall(text):
        fields: dict[str, str] = {}
        for m in re.finditer(r"(\w+)\s*=\s*", body):
            name = m.group(1).lower()
            rest = body[m.end():].lstrip()
            if not rest:
                continue
            if rest[0] == "{":
                depth = 0
                end = len(rest)
                for pos, ch in enumerate(rest):
                    depth += (ch == "{") - (ch == "}")
                    if depth == 0:
                        end = pos
                        break
                raw = rest[1:end]
            elif rest[0] == '"':
                end = rest.index('"', 1)
                raw = rest[1:end]
            else:
                raw = rest.split(",", 1)[0]
            fields[name] = strip_tex(raw)
        entries.append({"key": key, "type": kind.lower(), "fields": fields})
    return entries


def cited_keys(tex: str) -> set[str]:
    keys: set[str] = set()
    for m in re.finditer(r"\\cite[a-zA-Z]*\s*(?:\[[^\]]*\])?\{([^}]*)\}", tex):
        keys.update(k.strip() for k in m.group(1).split(",") if k.strip())
    return keys


def bib_authors(entry: dict) -> list[str]:
    raw = entry["fields"].get("author", "")
    return [a.strip() for a in re.split(r"\s+and\s+", raw) if a.strip()]


def arxiv_id(entry: dict) -> str | None:
    blob = " ".join(entry["fields"].get(f, "") for f in ("note", "eprint", "journal", "url"))
    m = re.search(r"(\d{4}\.\d{4,5})(v\d+)?", blob)
    return m.group(1) if m else None


def entry_url(entry: dict) -> str | None:
    blob = entry["fields"].get("howpublished", "") + " " + entry["fields"].get("url", "")
    m = re.search(r"https?://[^\s}\\]+", blob)
    return m.group(0).rstrip(".,") if m else None


# ---------------------------------------------------------------- lookups


def lookup_arxiv(aid: str) -> dict:
    status, body = fetch("https://export.arxiv.org/api/query?id_list=" + aid)
    out = {"source": "arxiv", "query": aid, "http": status}
    if status != 200:
        out["error"] = body or ("HTTP " + str(status))
        return out
    entries = re.findall(r"<entry>(.*?)</entry>", body, re.S)
    if not entries:
        out["resolved"] = False
        return out
    e = entries[0]

    def tag(name: str) -> str:
        m = re.search("<" + name + ">(.*?)</" + name + ">", e, re.S)
        return html.unescape(re.sub(r"\s+", " ", m.group(1)).strip()) if m else ""

    out.update(
        resolved=True,
        title=tag("title"),
        authors=[html.unescape(a.strip()) for a in re.findall(r"<name>(.*?)</name>", e, re.S)],
        published=tag("published"),
        updated=tag("updated"),
        doi=tag("arxiv:doi"),
        comment=tag("arxiv:comment"),
        journal_ref=tag("arxiv:journal_ref"),
        id=tag("id"),
    )
    return out


def lookup_openalex(title: str, limit: int = 5) -> dict:
    q = urllib.parse.quote(re.sub(r"[^\w\s-]", " ", title))
    status, body = fetch(
        "https://api.openalex.org/works?filter=title.search:" + q + "&per-page=" + str(limit)
    )
    out: dict = {"source": "openalex", "query": title, "http": status, "hits": []}
    if status != 200:
        out["error"] = body or ("HTTP " + str(status))
        return out
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        out["error"] = "bad json: " + str(exc)
        return out
    for w in data.get("results", []):
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        out["hits"].append(
            {
                "title": w.get("display_name"),
                "venue": src.get("display_name"),
                "year": w.get("publication_year"),
                "date": w.get("publication_date"),
                "type": w.get("type"),
                "doi": w.get("doi"),
                "url": loc.get("landing_page_url"),
                "authors": [
                    (a.get("author") or {}).get("display_name", "")
                    for a in w.get("authorships", [])
                ],
            }
        )
    return out


def lookup_s2(title: str, limit: int = 5) -> dict:
    """Semantic Scholar cross-check. Rate-limited without a key; failures are fine."""
    q = urllib.parse.quote(title)
    status, body = fetch(
        "https://api.semanticscholar.org/graph/v1/paper/search?query="
        + q
        + "&limit="
        + str(limit)
        + "&fields=title,year,venue,publicationVenue,externalIds,authors,publicationTypes"
    )
    out: dict = {"source": "semanticscholar", "query": title, "http": status, "hits": []}
    if status != 200:
        out["error"] = body or ("HTTP " + str(status))
        return out
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        out["error"] = "bad json: " + str(exc)
        return out
    for p in data.get("data", []) or []:
        out["hits"].append(
            {
                "title": p.get("title"),
                "venue": p.get("venue"),
                "year": p.get("year"),
                "type": p.get("publicationTypes"),
                "ids": p.get("externalIds"),
                "authors": [a.get("name", "") for a in p.get("authors", [])],
            }
        )
    return out


def lookup_venue(title: str) -> dict:
    primary = lookup_openalex(title)
    time.sleep(1.0)
    return {
        "source": "venue",
        "query": title,
        "openalex": primary,
        "semanticscholar": lookup_s2(title),
    }


def lookup_doi(doi: str) -> dict:
    doi = doi.replace("https://doi.org/", "").strip()
    status, body = fetch(
        "https://doi.org/" + urllib.parse.quote(doi),
        accept="application/vnd.citationstyles.csl+json",
    )
    out = {"source": "doi", "query": doi, "http": status}
    if status != 200:
        out["error"] = body or ("HTTP " + str(status))
        return out
    try:
        d = json.loads(body)
    except json.JSONDecodeError as exc:
        out["error"] = "bad json: " + str(exc)
        return out
    out.update(
        title=d.get("title"),
        container=d.get("container-title"),
        year=(d.get("issued", {}).get("date-parts") or [[None]])[0][0],
        authors=[
            " ".join(filter(None, [a.get("given"), a.get("family")])) or a.get("literal", "")
            for a in d.get("author", [])
        ],
        volume=d.get("volume"),
        issue=d.get("issue"),
        page=d.get("page"),
        publisher=d.get("publisher"),
    )
    return out


def lookup_web(url: str) -> dict:
    status, body = fetch(url)
    out = {"source": "web", "query": url, "http": status}
    m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
    if m:
        out["page_title"] = html.unescape(re.sub(r"\s+", " ", m.group(1)).strip())
    if status == 0:
        out["error"] = body
    return out


# ---------------------------------------------------------------- driver


def classify(entry: dict) -> str:
    if arxiv_id(entry):
        return "arxiv"
    if entry["fields"].get("doi"):
        return "doi"
    if entry["type"] == "misc" or entry_url(entry):
        return "web"
    return "venue"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/phase3/evidence/bib_lookups.json")
    ap.add_argument("--only", nargs="*", help="restrict to these keys")
    ap.add_argument("--include-uncited", action="store_true")
    ap.add_argument("--search", nargs="*", help="ad-hoc free-text venue searches")
    args = ap.parse_args()

    if args.search:
        for q in args.search:
            print(json.dumps(lookup_venue(q), indent=2, ensure_ascii=False))
            time.sleep(PAUSE)
        return 0

    entries = parse_bib(BIB.read_text(encoding="utf-8"))
    cited = cited_keys(TEX.read_text(encoding="utf-8"))

    todo = [e for e in entries if args.include_uncited or e["key"] in cited]
    if args.only:
        todo = [e for e in todo if e["key"] in args.only]

    print(
        f"{len(entries)} entries in bib, {len(cited)} cited, checking {len(todo)}",
        file=sys.stderr,
    )

    results = []
    for i, e in enumerate(todo):
        kind = classify(e)
        claimed = {
            "type": e["type"],
            "title": e["fields"].get("title", ""),
            "authors": bib_authors(e),
            "year": e["fields"].get("year", ""),
            "venue": e["fields"].get("booktitle") or e["fields"].get("journal", ""),
            "doi": e["fields"].get("doi", ""),
            "note": e["fields"].get("note", ""),
            "url": entry_url(e),
        }
        print(f"  [{i + 1}/{len(todo)}] {e['key']} via {kind}", file=sys.stderr)
        if kind == "arxiv":
            found = lookup_arxiv(arxiv_id(e))
        elif kind == "doi":
            found = lookup_doi(e["fields"]["doi"])
        elif kind == "web":
            found = lookup_web(entry_url(e))
        else:
            found = lookup_venue(claimed["title"])
        results.append(
            {
                "key": e["key"],
                "cited": e["key"] in cited,
                "lookup": kind,
                "claimed": claimed,
                "found": found,
            }
        )
        time.sleep(PAUSE)

    out_path = REPO / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print("wrote " + str(out_path), file=sys.stderr)

    uncited = sorted({e["key"] for e in entries} - cited)
    print("\nUNCITED (" + str(len(uncited)) + "): " + ", ".join(uncited), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
