---
name: quorum-reports
description: Generate cited, auditable investment thesis reports as HTML/PDF stored in object storage with expiring share links and compliance watermarks. Use when building report templates, PDF export, or shareable report URLs.
---

# Quorum Report Generation

## Output requirements

- Every claim in report links to evidence source span
- Watermark: "Not investment advice"
- Store in R2/S3 — `reports.storage_url`, `reports.expires_at`
- Share link with org-scoped auth or signed URL

## Salvage templates

- `financial-data-ingestion/reports/templates/agent_report.html`
- `financial-data-ingestion/reports/pdf_generator.py`
- `financial-data-ingestion/reports/agent_report_orchestrator.py`

## Service flow

```python
async def generate_report(run_id: UUID, org_id: UUID) -> Report:
    run = await analysis_service.get_run(run_id, org_id)
    claims = await evidence_service.get_claims_with_evidence(run_id)
    html = template.render(run=run, claims=claims, disclaimer=DISCLAIMER)
    pdf_bytes = await pdf_service.from_html(html)
    url = await storage.upload(f"{org_id}/{run_id}/report.pdf", pdf_bytes)
    return await report_repo.create(org_id, run_id, storage_url=url, expires_at=...)
```

## Template sections

1. Executive summary + conviction score
2. Bull case / bear case (from debate transcripts)
3. Risk committee dissent summary
4. Final recommendation with evidence footnotes
5. Methodology + data sources + run timestamp
6. Disclaimer block

## Rules

- Never write reports to local disk in production
- Include `run_id` and `prompt_version` in footer for audit
- PDF generation in worker — not blocking API request
