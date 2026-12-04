"""Evaluation script for Kindling Paper-to-Repo Linker (Phase 2).

Reads data/ground_truth.csv, runs link_work on each paper, and reports:
(a) Precision of high and medium links
(b) How many NONE papers were correctly Unlinked
(c) A table of every mismatch with its tier, confidence, and evidence snippet.
"""

import csv
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.clients.github import GitHubClient
from app.clients.openalex import OpenAlexClient
from app.linker.linker import best_link, link_work
from app.linker.models import Link
from app.linker.normalizer import clean_doi


def format_evidence_snippet(ev: Dict[str, Any], max_len: int = 50) -> str:
    """Format evidence dictionary into a concise snippet for display."""
    if not ev:
        return "-"
    rule = ev.get("rule", "")
    snippet = ev.get("snippet") or ev.get("matched_url") or ""
    text = f"[{rule}] {snippet}" if rule else str(snippet)
    if len(text) > max_len:
        return text[:max_len - 3] + "..."
    return text


def run_evaluation(csv_path: Optional[Path] = None, refresh: bool = False) -> None:
    path = csv_path or (PROJECT_ROOT / "data" / "ground_truth.csv")
    if not path.exists():
        print(f"Error: Ground truth CSV not found at {path}")
        sys.exit(1)

    print("=" * 80)
    print("KINDLING PAPER-TO-REPO LINKER EVALUATION (PHASE 2)")
    print(f"Dataset: {path} (refresh={refresh})")
    print("=" * 80)

    rows: List[Dict[str, str]] = []
    with open(path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            if r.get("doi"):
                rows.append({"doi": clean_doi(r["doi"]), "expected_repo": r["expected_repo"].strip()})

    total_papers = len(rows)
    print(f"Loaded {total_papers} test papers from ground truth.\n")

    openalex = OpenAlexClient()
    github = GitHubClient()

    none_total = 0
    none_correct = 0

    high_med_total = 0
    high_med_correct = 0

    overall_correct = 0
    mismatches: List[Dict[str, Any]] = []

    print(f"{'#':<3} {'DOI':<32} {'Expected':<28} {'Predicted':<28} {'Tier':<10} {'Conf':<6} {'Result'}")
    print("-" * 125)

    for idx, row in enumerate(rows, 1):
        doi = row["doi"]
        expected = row["expected_repo"]
        is_none_expected = (expected.upper() == "NONE")
        if is_none_expected:
            none_total += 1

        try:
            work = openalex.get_work_by_doi(doi)
            links = link_work(
                work,
                openalex_client=openalex,
                github_client=github,
                persist=True,
                resumable=not refresh,
            )
            best = best_link(links, work=work)
        except Exception as exc:
            print(f"Error evaluating DOI {doi}: {exc}")
            best = None
            links = []

        predicted = best.repo if (best and best.is_linked) else "NONE"
        tier = best.tier if best else "unlinked"
        conf = best.confidence if best else 0.0
        ev = best.evidence if best else {}

        # Matching check (case-insensitive full_name comparison)
        matched = False
        if is_none_expected:
            matched = (predicted.upper() == "NONE")
            if matched:
                none_correct += 1
        else:
            matched = (predicted.lower() == expected.lower())

        if matched:
            overall_correct += 1
            status_str = "[OK]"
        else:
            status_str = "[FAIL]"
            mismatches.append({
                "idx": idx,
                "doi": doi,
                "expected": expected,
                "predicted": predicted,
                "tier": tier,
                "confidence": conf,
                "evidence": ev,
            })

        # Track high and medium links precision
        if predicted.upper() != "NONE":
            # Link candidate was produced
            conf_label = best.confidence_tier_label if best else "unlinked"
            if conf_label in ("high", "medium"):
                high_med_total += 1
                if matched:
                    high_med_correct += 1

        print(
            f"{idx:<3} {doi[:30]:<32} {expected[:26]:<28} {predicted[:26]:<28} "
            f"{tier:<10} {conf:<6.2f} {status_str}"
        )

    print("\n" + "=" * 80)
    print("EVALUATION METRICS SUMMARY")
    print("=" * 80)

    # (a) Precision of high and medium links
    if high_med_total > 0:
        high_med_precision = (high_med_correct / high_med_total) * 100.0
        print(f"(a) Precision of High & Medium Links: {high_med_precision:.1f}% ({high_med_correct}/{high_med_total})")
    else:
        print("(a) Precision of High & Medium Links: N/A (no high/medium links returned)")

    # (b) How many NONE papers were correctly Unlinked
    if none_total > 0:
        none_precision = (none_correct / none_total) * 100.0
        print(f"(b) NONE Papers Correctly Unlinked:   {none_precision:.1f}% ({none_correct}/{none_total})")
    else:
        print("(b) NONE Papers Correctly Unlinked:   N/A (no NONE papers in ground truth)")

    overall_acc = (overall_correct / total_papers) * 100.0 if total_papers else 0.0
    print(f"    Overall Ground Truth Accuracy:    {overall_acc:.1f}% ({overall_correct}/{total_papers})")

    # (c) Table of mismatches
    print("\n" + "=" * 80)
    print(f"(c) TABLE OF MISMATCHES ({len(mismatches)} total)")
    print("=" * 80)

    if not mismatches:
        print("Congratulations! Zero mismatches found on ground truth set.")
    else:
        print(f"{'#':<3} {'DOI':<30} {'Expected':<26} {'Predicted':<26} {'Tier':<10} {'Conf':<6} {'Evidence'}")
        print("-" * 125)
        for m in mismatches:
            ev_str = format_evidence_snippet(m["evidence"], max_len=40)
            print(
                f"{m['idx']:<3} {m['doi'][:28]:<30} {m['expected'][:24]:<26} "
                f"{m['predicted'][:24]:<26} {m['tier']:<10} {m['confidence']:<6.2f} {ev_str}"
            )

    print("=" * 80)


if __name__ == "__main__":
    refresh_mode = "--refresh" in sys.argv
    run_evaluation(refresh=refresh_mode)
