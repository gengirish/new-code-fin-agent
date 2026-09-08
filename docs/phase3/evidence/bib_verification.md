# Bibliography verification — Phase III report

**Date of check:** 2026-09-08
**Bibliography:** `docs/phase3/Myreferences.bib`
**Report:** `docs/phase3/Phase3_Project_Report.tex`
**Harness:** `scripts/phase3_bib_verify.py` (re-runnable)
**Raw lookup responses:** `docs/phase3/evidence/bib_lookups.json`

## What was checked and how

Every entry cited by the report was checked against the authoritative record.
Nothing here was verified from memory.

| Entry class | Authority consulted |
| --- | --- |
| arXiv preprints | arXiv Atom API by id (`export.arxiv.org/api/query?id_list=`) — the id must resolve **and** the returned title and author list must match the entry |
| Conference / journal papers | OpenAlex title search, then the venue's own proceedings listing (PMLR `v70`/`v235`, `papers.nips.cc`, OpenReview) |
| DOIs | `doi.org` content negotiation (`application/vnd.citationstyles.csl+json`) |
| Web / documentation | Direct HTTP fetch; page must be live and titled as cited |

DBLP was in the original plan but is **not** usable programmatically: `dblp.org`
now serves an Anubis bot-protection interstitial to non-browser clients, so its
"API" returns a challenge page rather than JSON. OpenAlex plus the primary
proceedings sites cover the same ground and answer without a challenge, so the
check is reproducible. Semantic Scholar was wired in as a cross-check but
rate-limited (HTTP 429) throughout and contributed nothing; the venue findings
below rest on OpenAlex plus the proceedings listing, which is the stronger
source anyway.

## Scope

The `.bib` held 35 entries. Only **16** are cited by the report — one fewer than
the 17 assumed, because `sec-books-records` sits in the Phase III block but is
never cited (see *Open item* below). The other 19 were removed rather than
verified, per the rule that an uncited entry earns no place in the bibliography.

**Outcome: 12 confirmed, 4 corrected, 0 unverifiable.** No cited work turned out
not to exist, so no claim in Section 2 needed rewriting and the report text is
unchanged apart from one citation-key rename.

## Cited entries

### Corrected (4)

| Key | Field | Claimed | Actual | Authority |
| --- | --- | --- | --- | --- |
| `liu2023fingpt` | author | Zhiyuan Liu; Jing Yang; Yue Wang | **Hongyang Yang; Xiao-Yang Liu; Christina Dan Wang** | arXiv 2306.06031 |
| | title | FinGPT: Open-source Financial… | FinGPT: Open-**S**ource Financial… | " |
| | id / title | arXiv:2306.06031, title matches | id resolves, title matches | " |
| `wu2024finagent` → **`zhang2024finagent`** | author | Shuaiwen Wu and others | **Wentao Zhang; Lingxuan Zhao; Haochong Xia; Shuo Sun; Jiaze Sun; Molei Qin; Xinyi Li; Yuqing Zhao; Yilei Zhao; Xinyu Cai; Longtao Zheng; Xinrun Wang; Bo An** | DOI 10.1145/3637528.3671801 |
| | title | FinAgent: A Multimodal Foundation Agent for Financial Trading | **A Multimodal Foundation Agent for Financial Trading: Tool-Augmented, Diversified, and Generalist** | " |
| | venue | ICML 2024 | **KDD 2024** (Proc. 30th ACM SIGKDD), pp. 4314–4325 | " |
| `wu2023autogen` | author | Ahmed Awadallah | **Ahmed Hassan Awadallah** | arXiv 2308.08155 |
| `temporal2025` | title | Durable Execution — Temporal Documentation | **Understanding Temporal — Temporal Documentation** | live page `<title>` |
| `pgvector` | title | …Similarity Search for PostgreSQL | …Similarity Search for **Postgres** | GitHub repo `<title>` |

`wu2024finagent` was the worst entry in the file: wrong first author, wrong
title, wrong venue. Only the year survived. Because the key encoded the wrong
author name, it was renamed to `zhang2024finagent` and both citations in
`Phase3_Project_Report.tex` (Sections 2 and 6) were updated. No prose changed —
the report refers to the system as "FinAgent", which is still correct; FinAgent
is the system name, not the paper title.

### Confirmed, with fields added (5)

These were right as cited. Missing identifiers were filled in so a reader can
resolve them without a search.

| Key | Verified as cited | Added |
| --- | --- | --- |
| `rashkin2023attribution` | Computational Linguistics **49(4), 777–840, 2023** — volume, number and page range all exact | `doi = 10.1162/coli_a_00486` |
| `gao2023rarr` | ACL 2023 (61st Annual Meeting) — arXiv preprint is 2022, proceedings year 2023 is correct | pages 16477–16508; `doi = 10.18653/v1/2023.acl-long.910`; booktitle refined to "(Volume 1: Long Papers)" |
| `du2024debate` | **ICML 2024** — arXiv preprint is 2305.14325 (2023), but the paper did appear in the 41st ICML, so the 2024 proceedings year is correct | PMLR series, vol. 235, pp. 11733–11763 |
| `guo2017calibration` | ICML 2017 (34th ICML) | PMLR series, vol. 70, pp. 1321–1330 |
| `kadavath2022know` | arXiv 2207.05221; title and first three authors exact | author list extended from 3 to 10 named authors + `and others` (the paper has 36) |

The two arXiv-year vs. proceedings-year candidates flagged in advance —
`du2024debate` and `gao2023rarr` — both turned out to be **correct** as cited.
The error class showed up somewhere else entirely (`wu2024finagent`'s venue).

### Confirmed unchanged (7)

| Key | Check | Result |
| --- | --- | --- |
| `kim2024financial` | arXiv 2407.17866 | Title and all three authors (Kim; Muhn; Nikolaev) match exactly |
| `xiao2024tradingagents` | arXiv 2412.20138 | Title and all four authors (Xiao; Sun; Luo; Wang) match exactly |
| `irving2018debate` | arXiv 1805.00899 | Title and all three authors match (arXiv renders the title lowercase; the entry's title case is correct style) |
| `lewis2020rag` | `papers.nips.cc` NeurIPS 2020 listing | Present in the 2020 proceedings; all twelve authors match in order. Volume 33 correct. No page range added — not verified from a primary source |
| `xiong2024confidence` | OpenReview | **ICLR 2024 poster** — venue and year as cited. Added `note = arXiv:2306.13063` |
| `postgresql-rls` | HTTP 200 | Live; page titled "PostgreSQL: Documentation: 18: 5.9. Row Security Policies" — the `/docs/current/` URL now serves v18 |
| `temporal2025`, `pgvector` | HTTP 200 | Live (titles corrected above) |

## Removed — uncited (19)

Present in the `.bib`, cited nowhere in the report, so removed rather than
verified. Sixteen are Phase II inheritances; `sec-books-records` is a Phase III
seed that never got a citation.

`amershi2019guidelines`, `basel2019`, `dettmers2023qlora`, `esma2018`,
`ferraiolo2001nist`, `flyio2024`, `langgraph2024`, `llama2024financial`,
`loughran2011liability`, `owasp2024`, `react2024`, `roy2019dnn`,
`schmidhuber2015deep`, `sec-books-records`, `sec2024edgar`, `text_summary`,
`yahoo2024api`, `yang2024llm`, `yoon2019timegan`

One of these is worth recording even though it was never checked:
`yang2024llm` carried `note = {arXiv:2507.22936v1}` — a mid-2025 arXiv id inside
an entry dated 2024. That entry could not have been transcribed from the record
it claims. It was dropped as uncited before the inconsistency mattered, but it
is the clearest evidence in the file that the seeded working set contained
invented metadata, which is what motivated this whole check.

## Open item for the author

**`sec-books-records`** (SEC Rule 204-2, books-and-records requirements for
investment advisers) was removed by the uncited rule, but it is a deliberate
Phase III seed and the report's auditability argument — the append-only
`audit_logs` design, the retention claims in Section 4 — is exactly what it
would support. Adding a citation for it in that section is probably what was
intended. Restoring it is a two-line change; the URL was not fetched, so it
would need verifying first. Left out rather than decided unilaterally, since
adding a citation changes what the report asserts.

## Rebuild

`Phase3_Project_Report.bbl` is a generated file committed alongside the source,
so bibliography edits do not reach the PDF until BibTeX reruns:

```
cd docs/phase3
pdflatex Phase3_Project_Report
bibtex   Phase3_Project_Report
pdflatex Phase3_Project_Report
pdflatex Phase3_Project_Report
```

The `VERIFY BEFORE SUBMISSION` header comment has been removed from
`Myreferences.bib`, since the verification it warned about has now been done and
recorded here.
