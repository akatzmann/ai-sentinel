#!/usr/bin/env python3
"""Reproducible OpenWiki structural audit and archived-change retrieval benchmark.

Zero external dependencies (Python 3 stdlib only; optional `rg` for grep baselines).
Measures:
  1. Structural & staleness health via sibling `wiki_scout.py check --json`.
  2. Automated retrieval quality (`R@1`, `R@3`, `R@5`, `MRR`) and end-to-end CLI
     latency (`median`, `P10`, `P90`, `P5`, `P95`) on single-change archived
     `openspec/changes/archive/*/proposal.md` histories where ground-truth
     `openwiki/` pages were committed alongside the archived change.

Usage:
  python3 .agents/skills/openwiki/scripts/bench_retrieval.py
  python3 .agents/skills/openwiki/scripts/bench_retrieval.py --repo /path/to/repo1 --repo /path/to/repo2
  python3 .agents/skills/openwiki/scripts/bench_retrieval.py --json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
WIKI_SCOUT = SCRIPT_DIR / "wiki_scout.py"

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "change", "for",
    "from", "has", "have", "in", "into", "is", "it", "its", "of", "on", "or",
    "proposal", "should", "so", "that", "the", "their", "this", "to", "use",
    "via", "was", "we", "when", "why", "will", "with", "without",
}

INDEX_BASENAMES = {"index.md", "instructions.md", "overview.md", "logbook.md"}


def run_cmd(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


def percentile(values: list[float], p: float) -> float:
    """Linear-interpolated percentile (0 <= p <= 100)."""
    if not values:
        return 0.0
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    k = (len(xs) - 1) * (p / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def latency_summary(samples_ms: list[float]) -> dict[str, float]:
    if not samples_ms:
        return {
            "count": 0,
            "median_ms": 0.0,
            "p5_ms": 0.0,
            "p10_ms": 0.0,
            "p90_ms": 0.0,
            "p95_ms": 0.0,
            "min_ms": 0.0,
            "max_ms": 0.0,
        }
    return {
        "count": len(samples_ms),
        "median_ms": round(percentile(samples_ms, 50.0), 1),
        "p5_ms": round(percentile(samples_ms, 5.0), 1),
        "p10_ms": round(percentile(samples_ms, 10.0), 1),
        "p90_ms": round(percentile(samples_ms, 90.0), 1),
        "p95_ms": round(percentile(samples_ms, 95.0), 1),
        "min_ms": round(min(samples_ms), 1),
        "max_ms": round(max(samples_ms), 1),
    }


def is_excluded_wiki_rel(rel_under_openwiki: str, exclude_prefixes: list[str]) -> bool:
    norm = rel_under_openwiki.replace("\\", "/").lstrip("/")
    for pref in exclude_prefixes:
        p = pref.replace("\\", "/").strip("/") + "/"
        if norm.startswith(p):
            return True
    return False


def is_content_wiki_page(rel_under_openwiki: str, exclude_prefixes: list[str]) -> bool:
    norm = rel_under_openwiki.replace("\\", "/").lstrip("/")
    if not norm.endswith(".md"):
        return False
    if is_excluded_wiki_rel(norm, exclude_prefixes):
        return False
    if Path(norm).name.lower() in INDEX_BASENAMES:
        return False
    return True


def strip_markdown(text: str) -> str:
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_~#>]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_query_from_proposal(proposal_path: Path) -> str:
    """Build a concise natural-language query from a proposal's heading + Why/Summary."""
    try:
        raw = proposal_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""

    # Strip optional YAML frontmatter
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            raw = parts[2]

    lines = raw.splitlines()
    title = ""
    why_lines: list[str] = []
    in_why = False

    for line in lines:
        s = line.strip()
        if not title and s.startswith("# "):
            title = re.sub(r"^#\s*(?:Change|Proposal|RFC)\s*:\s*", "", s, flags=re.IGNORECASE).strip()
            continue
        if re.match(r"^##\s+(?:Why|Summary|Problem|Context|Motivation)\b", s, flags=re.IGNORECASE):
            in_why = True
            continue
        if in_why:
            if s.startswith("## "):
                break
            if s and not s.startswith("|") and not s.startswith("```"):
                why_lines.append(s)
                if len(" ".join(why_lines).split()) >= 18:
                    break

    parts_text: list[str] = []
    if title:
        parts_text.append(strip_markdown(title))
    if why_lines:
        first_sent = re.split(r"(?<=[.!?])\s+", strip_markdown(" ".join(why_lines)), maxsplit=1)[0]
        parts_text.append(first_sent)

    combined = " ".join(parts_text).strip()
    if not combined:
        # Fallback to archived directory slug (strip leading YYYY-MM-DD-)
        slug = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", proposal_path.parent.name)
        combined = slug.replace("-", " ")

    # Keep query compact (~12 words max) for realistic search phrasing
    words = combined.split()
    return " ".join(words[:12])


def audit_repo(repo: Path, exclude_prefixes: list[str]) -> dict[str, Any]:
    commits_proc = run_cmd(["git", "-C", str(repo), "rev-list", "--count", "HEAD"])
    commits = int(commits_proc.stdout.strip()) if commits_proc.returncode == 0 and commits_proc.stdout.strip().isdigit() else 0

    arch_dir = repo / "openspec" / "changes" / "archive"
    archived_changes = len([d for d in arch_dir.iterdir() if d.is_dir()]) if arch_dir.exists() else 0

    openwiki_dir = repo / "openwiki"
    if not openwiki_dir.exists():
        return {
            "repo": repo.name,
            "commits": commits,
            "archived_changes": archived_changes,
            "has_openwiki": False,
        }

    chk = run_cmd([sys.executable, "-B", str(WIKI_SCOUT), "check", "--root", str(openwiki_dir), "--json"])
    data = json.loads(chk.stdout) if chk.stdout.strip() else {}
    summary = data.get("summary", {})

    # Count project wiki pages (excluding specified prefixes and INSTRUCTIONS/index)
    all_md = [
        p.relative_to(openwiki_dir).as_posix()
        for p in openwiki_dir.rglob("*.md")
        if not any(part.startswith(".") for part in p.relative_to(openwiki_dir).parts)
    ]
    project_pages = [
        rel for rel in all_md
        if not is_excluded_wiki_rel(rel, exclude_prefixes)
        and Path(rel).name.lower() not in {"instructions.md", "index.md"}
    ]
    adrs = [rel for rel in project_pages if rel.startswith("adr/")]
    caveats = [rel for rel in project_pages if rel.startswith("caveats/")]

    # Filter errors/warnings to project scope when exclude_prefixes is set
    def in_scope(item: dict[str, Any]) -> bool:
        p = str(item.get("path", ""))
        rel = p[len("openwiki/"):] if p.startswith("openwiki/") else p
        return not is_excluded_wiki_rel(rel, exclude_prefixes)

    scoped_errors = [e for e in data.get("errors", []) if in_scope(e)]
    scoped_warnings = [w for w in data.get("warnings", []) if in_scope(w)]
    scoped_broken = [e for e in scoped_errors if e.get("code") == "broken_link"]
    scoped_stale = [w for w in scoped_warnings if w.get("code") == "stale_page"]

    return {
        "repo": repo.name,
        "commits": commits,
        "archived_changes": archived_changes,
        "has_openwiki": True,
        "checked_pages_total": data.get("checked_pages", 0),
        "project_pages": len(project_pages),
        "adrs": len(adrs),
        "caveats": len(caveats),
        "errors": len(scoped_errors),
        "broken_links": len(scoped_broken),
        "stale_pages": len(scoped_stale),
        "warnings": len(scoped_warnings),
        "provenance_coverage_pct": summary.get("provenance_coverage_pct", 0.0),
    }


def extract_ground_truth_cases(repo: Path, exclude_prefixes: list[str]) -> list[dict[str, Any]]:
    """Extract single-change archived proposals paired with co-committed openwiki pages."""
    arch_dir = repo / "openspec" / "changes" / "archive"
    openwiki_dir = repo / "openwiki"
    if not arch_dir.exists() or not openwiki_dir.exists():
        return []

    existing_wiki = {
        p.relative_to(openwiki_dir).as_posix()
        for p in openwiki_dir.rglob("*.md")
        if is_content_wiki_page(p.relative_to(openwiki_dir).as_posix(), exclude_prefixes)
    }
    if not existing_wiki:
        return []

    cases: list[dict[str, Any]] = []
    for change_dir in sorted(d for d in arch_dir.iterdir() if d.is_dir()):
        proposal = change_dir / "proposal.md"
        if not proposal.exists():
            continue

        rel_proposal = proposal.relative_to(repo).as_posix()
        # Find commits that added/renamed this archived proposal
        log_proc = run_cmd([
            "git", "-C", str(repo), "log", "--diff-filter=AR",
            "--format=%H", "-n", "1", "--", rel_proposal,
        ])
        commit_sha = log_proc.stdout.strip()
        if not commit_sha:
            continue

        files_proc = run_cmd([
            "git", "-C", str(repo), "show", "--pretty=format:", "--name-only", commit_sha,
        ])
        touched = [ln.strip() for ln in files_proc.stdout.splitlines() if ln.strip()]

        # Exclude bulk-archive commits touching >1 distinct archived change directory
        archived_dirs_in_commit = {
            parts[3]
            for f in touched
            for parts in [f.split("/")]
            if len(parts) >= 4 and parts[:3] == ["openspec", "changes", "archive"]
        }
        if len(archived_dirs_in_commit) != 1:
            continue

        gt_pages = sorted({
            f[len("openwiki/"):]
            for f in touched
            if f.startswith("openwiki/")
            and f[len("openwiki/"):] in existing_wiki
        })
        if not gt_pages:
            continue

        query = extract_query_from_proposal(proposal)
        if not query:
            continue

        cases.append({
            "repo": repo.name,
            "repo_path": str(repo),
            "change": change_dir.name,
            "commit": commit_sha[:8],
            "query": query,
            "ground_truth": gt_pages,
        })

    return cases


def search_wiki_scout(openwiki_dir: Path, query: str, exclude_prefixes: list[str]) -> tuple[list[str], float]:
    t0 = time.perf_counter()
    proc = run_cmd([
        sys.executable, "-B", str(WIKI_SCOUT), "search",
        "--root", str(openwiki_dir), query, "--limit", "10", "--json",
    ])
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0 or not proc.stdout.strip():
        return [], elapsed_ms
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return [], elapsed_ms

    ranked: list[str] = []
    for hit in payload.get("results", []):
        raw_path = str(hit.get("path", "")).replace("\\", "/")
        rel = raw_path[len("openwiki/"):] if raw_path.startswith("openwiki/") else raw_path
        if is_content_wiki_page(rel, exclude_prefixes) and rel not in ranked:
            ranked.append(rel)
    return ranked, elapsed_ms


def search_rg_or_ranked(openwiki_dir: Path, query: str, exclude_prefixes: list[str]) -> tuple[list[str], float]:
    tokens = sorted({
        tok.lower()
        for tok in re.findall(r"[A-Za-z0-9_]+", query)
        if len(tok) >= 3 and tok.lower() not in STOPWORDS
    })
    if not tokens:
        return [], 0.0

    pattern = "(" + "|".join(re.escape(t) for t in tokens) + ")"
    cmd = ["rg", "-i", "-o", "--no-heading", "--glob", "*.md", pattern, str(openwiki_dir)]
    t0 = time.perf_counter()
    proc = run_cmd(cmd)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    # Score each file by (distinct matched query tokens, total hit count)
    distinct_hits: dict[str, set[str]] = {}
    total_hits: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        if ":" not in line:
            continue
        file_part, match_part = line.split(":", 1)
        try:
            rel = Path(file_part).resolve().relative_to(openwiki_dir.resolve()).as_posix()
        except ValueError:
            continue
        if not is_content_wiki_page(rel, exclude_prefixes):
            continue
        distinct_hits.setdefault(rel, set()).add(match_part.strip().lower())
        total_hits[rel] = total_hits.get(rel, 0) + 1

    ranked = sorted(
        total_hits.keys(),
        key=lambda rel: (-len(distinct_hits[rel]), -total_hits[rel], rel),
    )
    return ranked, elapsed_ms


def search_rg_literal(openwiki_dir: Path, query: str, exclude_prefixes: list[str]) -> tuple[list[str], float]:
    cmd = ["rg", "-i", "-F", "-l", "--glob", "*.md", query, str(openwiki_dir)]
    t0 = time.perf_counter()
    proc = run_cmd(cmd)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    ranked: list[str] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rel = Path(line).resolve().relative_to(openwiki_dir.resolve()).as_posix()
        except ValueError:
            continue
        if is_content_wiki_page(rel, exclude_prefixes) and rel not in ranked:
            ranked.append(rel)
    return ranked, elapsed_ms


def score_ranking(ranked: list[str], ground_truth: list[str]) -> tuple[int, int, int, float]:
    gt_set = set(ground_truth)
    first_rank = None
    for idx, rel in enumerate(ranked, start=1):
        if rel in gt_set:
            first_rank = idx
            break
    if first_rank is None:
        return 0, 0, 0, 0.0
    return (
        1 if first_rank <= 1 else 0,
        1 if first_rank <= 3 else 0,
        1 if first_rank <= 5 else 0,
        1.0 / first_rank,
    )


def evaluate_method(
    cases: list[dict[str, Any]],
    exclude_prefixes: list[str],
    fn,
) -> dict[str, Any]:
    r1 = r3 = r5 = 0
    mrr_sum = 0.0
    latencies_ms: list[float] = []

    for case in cases:
        openwiki_dir = Path(case["repo_path"]) / "openwiki"
        ranked, elapsed_ms = fn(openwiki_dir, case["query"], exclude_prefixes)
        latencies_ms.append(elapsed_ms)
        h1, h3, h5, rr = score_ranking(ranked, case["ground_truth"])
        r1 += h1
        r3 += h3
        r5 += h5
        mrr_sum += rr

    n = len(cases)
    return {
        "n": n,
        "r1": round(r1 / n, 4) if n else 0.0,
        "r3": round(r3 / n, 4) if n else 0.0,
        "r5": round(r5 / n, 4) if n else 0.0,
        "mrr": round(mrr_sum / n, 4) if n else 0.0,
        "hits_at_1": r1,
        "hits_at_3": r3,
        "hits_at_5": r5,
        "latency": latency_summary(latencies_ms),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run reproducible OpenWiki structural audit and archived-change retrieval benchmark."
    )
    parser.add_argument(
        "--repo",
        action="append",
        dest="repos",
        help="Target repository path (repeatable; defaults to current working directory).",
    )
    parser.add_argument(
        "--exclude-wiki-prefix",
        action="append",
        dest="exclude_prefixes",
        default=[],
        help="Optional openwiki/ relative prefix to exclude from project-doc scoring (e.g. user/, teams/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON instead of Markdown summary tables.",
    )
    args = parser.parse_args()

    if not WIKI_SCOUT.exists():
        print(f"error: sibling wiki_scout.py not found at {WIKI_SCOUT}", file=sys.stderr)
        return 2

    repo_paths = [Path(r).resolve() for r in (args.repos or ["."])]
    exclude_prefixes = list(args.exclude_prefixes)

    audits = [audit_repo(repo, exclude_prefixes) for repo in repo_paths]

    all_cases: list[dict[str, Any]] = []
    cases_by_repo: dict[str, int] = {}
    for repo in repo_paths:
        rcases = extract_ground_truth_cases(repo, exclude_prefixes)
        cases_by_repo[repo.name] = len(rcases)
        all_cases.extend(rcases)

    has_rg = shutil.which("rg") is not None
    retrieval: dict[str, Any] = {
        "total_cases": len(all_cases),
        "cases_by_repo": cases_by_repo,
        "rg_available": has_rg,
        "methods": {},
    }

    if all_cases:
        retrieval["methods"]["wiki_scout_fts5"] = evaluate_method(
            all_cases, exclude_prefixes, search_wiki_scout
        )
        if has_rg:
            retrieval["methods"]["rg_or_ranked"] = evaluate_method(
                all_cases, exclude_prefixes, search_rg_or_ranked
            )
            retrieval["methods"]["rg_literal"] = evaluate_method(
                all_cases, exclude_prefixes, search_rg_literal
            )

    report = {
        "cohort": {
            "repo_count": len(audits),
            "total_commits": sum(a.get("commits", 0) for a in audits),
            "total_archived_changes": sum(a.get("archived_changes", 0) for a in audits),
            "total_project_pages": sum(a.get("project_pages", 0) for a in audits),
            "total_errors": sum(a.get("errors", 0) for a in audits),
            "total_broken_links": sum(a.get("broken_links", 0) for a in audits),
            "total_stale_pages": sum(a.get("stale_pages", 0) for a in audits),
        },
        "audits": audits,
        "retrieval": retrieval,
    }

    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    print("## Structural Audit (`wiki_scout.py check --json`)\n")
    print("| Repo | Commits | Archived Changes | Project Pages (ADRs / Caveats) | Err / Broken / Stale |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for a in audits:
        if not a.get("has_openwiki"):
            continue
        print(
            f"| {a['repo']} | {a['commits']} | {a['archived_changes']} | "
            f"{a['project_pages']} ({a['adrs']} / {a['caveats']}) | "
            f"{a['errors']} / {a['broken_links']} / {a['stale_pages']} |"
        )
    c = report["cohort"]
    repo_word = "repo" if c["repo_count"] == 1 else "repos"
    print(
        f"\n**Cohort total ({c['repo_count']} {repo_word}):** {c['total_commits']} commits, "
        f"{c['total_archived_changes']} archived changes, {c['total_project_pages']} project wiki pages, "
        f"{c['total_errors']} errors, {c['total_broken_links']} broken links, {c['total_stale_pages']} stale pages.\n"
    )

    print(f"## Archived-Change Retrieval Benchmark (`n = {retrieval['total_cases']}`)\n")
    if not all_cases:
        print("No single-change archived proposals with co-committed openwiki/ pages found.")
        return 0

    print("| Method | R@1 | R@3 | R@5 | MRR | Median (ms) | P10-P90 (ms) | P5-P95 (ms) |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    labels = {
        "wiki_scout_fts5": "`wiki_scout.py search` (FTS5/BM25)",
        "rg_or_ranked": "Tuned count-ranked `rg` OR",
        "rg_literal": "Literal `rg`",
    }
    for key, label in labels.items():
        m = retrieval["methods"].get(key)
        if not m:
            continue
        lat = m["latency"]
        print(
            f"| {label} | {m['r1']:.2f} | {m['r3']:.2f} | {m['r5']:.2f} | {m['mrr']:.2f} | "
            f"{lat['median_ms']:.1f} | {lat['p10_ms']:.1f}-{lat['p90_ms']:.1f} | "
            f"{lat['p5_ms']:.1f}-{lat['p95_ms']:.1f} |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
