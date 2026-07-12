"""Audit Vercel projects for inactive / low-traffic candidates."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

TEAM_ID = "team_PsUWYasoQF6BYqGVcJUyL8wt"
SCOPE = "girish-hiremaths-projects"

# Explicit keep list — active products, client sites, current work
KEEP = {
    "frontend",
    "quorum",
    "fin-ai-analyst",
    "finai-dashboard",
    "ai-financial-analyst",
    "financial-insights",
    "forgeid",
    "forgeid-api",
    "dashboard",
    "citeforge",
    "aios-landing",
    "chairos",
    "gaas",
    "movemore",
    "job-hunt-forge",
    "ai-native-agency",
    "pdfforge-frontend",
    "complianceforge",
    "interviewcopilot",
    "buildwithaigiri",
    "learning-bootcamp",
    "training-feedback",
    "linkedin-post-generator",
    "maidaan-academy",
    "localflash",
    "hrms-intelliforge",
    "ycworthy",
    "interview-with-giri",
    "demo-profile-master",  # srikanth.digital — client site
    "avinash-upadhyay-profile",
    "reshma-jabeen-profile",
    "pavithra-hiremath-portfolio",
    "krishna-inamdar-portfolio",
    "prashant-timmapur-digital",
    "rohini-devan-digital",
    "sonali-dutta-digital",
    "visakh-vs-digital",
}


def load_token() -> str:
    candidates = [
        Path.home() / ".vercel" / "auth.json",
        Path(os.environ.get("APPDATA", "")) / "com.vercel.cli" / "Data" / "auth.json",
    ]
    for path in candidates:
        if path.exists():
            token = json.loads(path.read_text(encoding="utf-8")).get("token")
            if token:
                return token
    raise SystemExit("No Vercel auth token found. Run: vercel login")


def api_get(path: str, token: str) -> dict:
    req = urllib.request.Request(
        f"https://api.vercel.com{path}",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def fetch_project_names(token: str) -> list[str]:
    names: list[str] = []
    until: int | None = None
    while True:
        qs = f"?teamId={TEAM_ID}&limit=100"
        if until:
            qs += f"&until={until}"
        batch = api_get(f"/v9/projects{qs}", token).get("projects", [])
        if not batch:
            break
        names.extend(p["name"] for p in batch)
        if len(batch) < 100:
            break
        until = batch[-1]["updatedAt"]
    return names


def fetch_project_detail(name: str, token: str) -> dict:
    try:
        return api_get(f"/v9/projects/{name}?teamId={TEAM_ID}", token)
    except urllib.error.HTTPError as exc:
        return {"name": name, "error": str(exc)}


def summarize_detail(p: dict) -> dict:
    now_ms = time.time() * 1000
    name = p.get("name", "")
    ld = p.get("latestDeployments") or []
    if not ld and p.get("latestDeployment"):
        ld = [p["latestDeployment"]]
    prod = next((d for d in ld if d.get("target") == "production"), ld[0] if ld else None)
    dep_at = prod.get("createdAt") or prod.get("created") if prod else None
    age_days = round((now_ms - dep_at) / 86_400_000, 1) if dep_at else None

    domains = p.get("domains") or p.get("alias") or []
    custom = [d for d in domains if "vercel.app" not in d and "now.sh" not in d]

    return {
        "name": name,
        "id": p.get("id"),
        "live": p.get("live"),
        "age_days": age_days,
        "custom_domains": custom,
        "all_domains": domains[:5],
        "framework": p.get("framework"),
        "error": p.get("error"),
    }


def main() -> None:
    token = load_token()
    names = fetch_project_names(token)
    rows: list[dict] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(fetch_project_detail, n, token): n for n in names}
        for fut in as_completed(futures):
            rows.append(summarize_detail(fut.result()))

    rows.sort(key=lambda x: x["name"])

    remove_now = [
        r
        for r in rows
        if r["name"] not in KEEP
        and not r.get("error")
        and not r["custom_domains"]
        and (r["age_days"] is None or r["age_days"] > 14)
    ]
    remove_review = [
        r
        for r in rows
        if r["name"] not in KEEP
        and not r.get("error")
        and r["custom_domains"]
        and r["live"] is False
    ]
    kept = [r for r in rows if r["name"] in KEEP]
    recent_experiments = [
        r
        for r in rows
        if r["name"] not in KEEP
        and not r.get("error")
        and not r["custom_domains"]
        and r["age_days"] is not None
        and r["age_days"] <= 14
    ]

    print(f"Team: https://vercel.com/{SCOPE}")
    print(f"Total projects: {len(rows)}")
    print("Traffic signal: Vercel 'live' flag (all show false = no recent requests)")
    print("Note: Runtime log analytics blocked (ExceedsBillingLimitError)")
    print()

    print(f"=== TIER 1: REMOVE NOW ({len(remove_now)}) — no custom domain, not on keep list, idle >14d ===")
    for r in sorted(remove_now, key=lambda x: -(x["age_days"] or 0)):
        age = f"{r['age_days']:.0f}d" if r["age_days"] is not None else "?d"
        print(f"  {age:>5}  {r['name']}")

    print()
    print(f"=== TIER 2: REVIEW ({len(remove_review)}) — custom domain but inactive ===")
    for r in sorted(remove_review, key=lambda x: x["name"]):
        age = f"{r['age_days']:.0f}d" if r["age_days"] is not None else "?d"
        print(f"  {age:>5}  {r['name']:<35}  {r['custom_domains'][0]}")

    print()
    print(f"=== KEEP ({len(kept)}) — explicit keep list ===")
    for r in sorted(kept, key=lambda x: x["name"]):
        dom = r["custom_domains"][0] if r["custom_domains"] else "(vercel.app)"
        age = f"{r['age_days']:.0f}d" if r["age_days"] is not None else "?d"
        print(f"  {age:>5}  {r['name']:<35}  {dom}")

    print()
    print(f"=== TIER 3: RECENT EXPERIMENTS ({len(recent_experiments)}) — deployed <14d, review ===")
    for r in sorted(recent_experiments, key=lambda x: x["name"]):
        age = f"{r['age_days']:.0f}d" if r["age_days"] is not None else "?d"
        print(f"  {age:>5}  {r['name']}")

    out_path = Path(__file__).resolve().parent / "vercel_audit.json"
    out_path.write_text(
        json.dumps(
            {
                "team": SCOPE,
                "total": len(rows),
                "remove_now": remove_now,
                "remove_review": remove_review,
                "keep": kept,
                "recent_experiments": recent_experiments,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nWrote {out_path}")
    print("\nRemove command (per project):")
    print(f"  vercel project remove <name> --scope {SCOPE} --yes")


if __name__ == "__main__":
    main()
