"""Print the verification and provenance report for every bundled standard.

Run this after editing anything under ``standards/``.  It answers the two
questions that matter before the Reference screen is used for transcription:

1. *How much of this data is actually verified, and against what?*
2. *What is broken?*

Findings are split by severity.  ``invalid`` findings are structural errors or
claims that cannot be reproduced - a ``VERIFIED`` row with no citation, a
duplicate id, a dot number outside 1-6.  Any of these makes the script exit
non-zero.  ``incomplete`` findings mean the dataset is honestly unfinished:
rows that are provisional and record no publication yet.  Those are reported
and counted, but the dataset is still *valid*, so the script exits 0.  That
distinction is the point of the whole phase: a dataset that admits it is
unverified is fine to ship; a dataset that lies about being verified is not.

The review phase is reported alongside it.  A dataset status answers *what is
this row claiming to be*; a review status answers *where has a human got to
with it*.  The two are reported together on purpose, because collapsing them is
how an extracted row starts looking like a verified one:

============================ ===============================================
``VERIFIED``                  a named human promoted it against a primary source
``SOURCE_MATCH_PENDING_REVIEW`` extracted and matching; nobody has read the page
``NEEDS_VISUAL_CHECK``        a page is identified but nobody has read the cells
``OCR_CANDIDATE``             an OCR reading exists; never evidence on its own
``PROVISIONAL``               plausible, uncited, and says so
``PLACEHOLDER``               a stand-in with no source behind it
``CONFLICTING``               two sources disagree and nothing was chosen
``DEPRECATED``                withdrawn, kept so ids stay resolvable
============================ ===============================================

None of the first four except ``VERIFIED`` may reach a learner, and none of
them may be promoted except through ``scripts/promote_verified.py``.

Usage::

    python scripts/standards_report.py              # human-readable
    python scripts/standards_report.py --json       # machine-readable
    python scripts/standards_report.py --standard ueb
    python scripts/standards_report.py --verbose    # list every finding
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config.paths import get_paths  # noqa: E402
from app.standards.models import Severity, Verification  # noqa: E402
from app.standards.registry import StandardRegistry  # noqa: E402
from app.standards.review_decisions import RECORDS_FILENAME, ReviewLog  # noqa: E402
from app.standards.review import (  # noqa: E402
    ARABIC_REVIEW_STATUSES,
    COMPARISON_CLASSES,
    QA_CLASSES,
    UEB_REVIEW_STATUSES,
)
from app.standards.validation import ValidationReport  # noqa: E402
from app.utils.errors import ConfigurationError  # noqa: E402

__all__ = ["main", "build_report", "build_review_report", "REVIEW_STATUS_ORDER"]

#: How many findings of each code to show when ``--verbose`` is not given.
_TOP_N = 5

REVIEW_DIR = REPO_ROOT / "source_material" / "review"

#: The review statuses this report counts, in the order a reviewer meets them.
#: The dataset statuses come from :class:`Verification`; the review ones come
#: from the queue builders, and are listed here so this report never silently
#: drops a status a builder can produce.
REVIEW_STATUS_ORDER: tuple[str, ...] = tuple(
    dict.fromkeys(
        ("VERIFIED", "SOURCE_MATCH_PENDING_REVIEW", "NEEDS_VISUAL_CHECK", "OCR_CANDIDATE")
        + tuple(UEB_REVIEW_STATUSES)
        + tuple(ARABIC_REVIEW_STATUSES)
    )
)


def _read_json(path: Path) -> dict[str, Any] | None:
    """Read a workpaper, or ``None`` when it is absent or unreadable.

    A missing workpaper is reported as missing rather than treated as zeros: a
    review count of zero that really means "nobody ran the script" would be the
    most dangerous number this report could print.
    """
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def build_review_report() -> dict:
    """Assemble the review-phase picture from the queue workpapers.

    Every number here is counted from a document on disk, and the document each
    count came from is named, so a reader can go and check it.
    """
    summary: dict[str, Any] = {
        "generated_by": "scripts/standards_report.py",
        "note": (
            "Dataset status is what a row claims to be; review status is how "
            "far a human has got with it. Only VERIFIED, recorded by "
            "scripts/promote_verified.py, may reach a learner. A row that is "
            "SOURCE_MATCH_PENDING_REVIEW, NEEDS_VISUAL_CHECK or OCR_CANDIDATE "
            "is a lead, not a result."
        ),
        "workpapers": {},
        "datasets": {},
        "queues": {},
        "unresolved_extraction_issues": [],
        "missing_source_locations": {},
    }

    # ------------------------------------------------------- dataset statuses
    datasets: dict[str, Any] = {}
    for standard_id, directory in (("ueb", REPO_ROOT / "standards" / "ueb"),
                                   ("arabic_2002", REPO_ROOT / "standards" / "arabic_2002")):
        if not directory.is_dir():
            continue
        by_status: dict[str, int] = {str(status): 0 for status in Verification.ALL}
        rows = 0
        for path in sorted(directory.glob("*.json")):
            if path.name in ("metadata.json", "standard.json"):
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
            for entry in payload.get("symbols", []):
                rows += 1
                status = str(entry.get("verification") or "")
                if status:
                    by_status[status] = by_status.get(status, 0) + 1
        datasets[standard_id] = {"rows": rows, "by_status": by_status}
    summary["datasets"] = datasets

    # ------------------------------------------------------------- UEB queues
    ueb_queue = _read_json(REVIEW_DIR / "ueb_verification_queue.json")
    qa = _read_json(REVIEW_DIR / "ueb_extraction_qa.json")
    comparison = _read_json(REVIEW_DIR / "ueb_project_vs_source.json")
    page_index = _read_json(REVIEW_DIR / "arabic_2002_page_index.json")
    arabic_queue = _read_json(REVIEW_DIR / "arabic_2002_verification_queue.json")

    summary["workpapers"] = {
        "ueb_verification_queue": bool(ueb_queue),
        "ueb_extraction_qa": bool(qa),
        "ueb_project_vs_source": bool(comparison),
        "arabic_2002_page_index": bool(page_index),
        "arabic_2002_verification_queue": bool(arabic_queue),
    }

    totals: dict[str, int] = {name: 0 for name in REVIEW_STATUS_ORDER}

    if ueb_queue:
        counts = ueb_queue.get("counts") or {}
        by_status = counts.get("by_review_status") or {}
        for name, value in by_status.items():
            totals[name] = totals.get(name, 0) + int(value)
        source_backed = 0
        missing_location = 0
        for record in ueb_queue.get("records") or ():
            if record.get("source_page") is not None and record.get("source_id"):
                source_backed += 1
            else:
                missing_location += 1
        summary["queues"]["ueb"] = {
            "queue_size": int(counts.get("queued") or 0),
            "excluded_no_verifiable_source": int(
                counts.get("excluded_no_verifiable_source") or 0
            ),
            "by_review_status": dict(by_status),
            "source_backed_candidates": source_backed,
            "records_without_source_location": missing_location,
            "batches": [
                {
                    "batch_id": batch.get("batch_id"),
                    "title": batch.get("title"),
                    "count": len(batch.get("entry_ids") or ()),
                }
                for batch in ueb_queue.get("batches") or ()
            ],
        }
        summary["missing_source_locations"]["ueb"] = missing_location

    if qa:
        counts = qa.get("counts") or {}
        labels = qa.get("section_labels") or {}
        uncorroborated = sorted(
            label for label, block in labels.items()
            if block.get("checked") and not block.get("corroborated")
        )
        not_checked = sorted(
            label for label, block in labels.items() if not block.get("checked")
        )
        extraction = {
            "records": int(qa.get("record_count") or 0),
            "unparsed": int(qa.get("unparsed_count") or 0),
            "reextraction_check": qa.get("reextraction_check"),
            "by_class": dict(counts),
            "unresolved_records": sum(
                int(counts.get(name) or 0)
                for name in QA_CLASSES if name != "MATCH"
            ),
            "section_labels_uncorroborated": uncorroborated,
            "section_labels_not_checked": not_checked,
        }
        summary["queues"]["ueb_extraction"] = extraction
        for label in uncorroborated:
            heading = (labels.get(label) or {}).get("document_heading")
            summary["unresolved_extraction_issues"].append({
                "issue": "section_label_not_in_source",
                "section_label": label,
                "document_heading": heading,
                "effect": "rows citing this section are not evidence of the source",
            })
        if not_checked:
            summary["unresolved_extraction_issues"].append({
                "issue": "section_labels_not_checked",
                "section_labels": not_checked,
                "effect": "the rulebook could not be read, so no label was confirmed",
            })

    if comparison:
        counts = comparison.get("counts") or {}
        matched = int(counts.get("EXACT_MATCH") or 0)
        disagreed = sum(
            int(counts.get(name) or 0)
            for name in COMPARISON_CLASSES
            if name not in ("EXACT_MATCH",)
        )
        summary["queues"]["ueb_source_comparison"] = {
            "project_rows": len(comparison.get("rows") or ()),
            "source_only_rows": len(comparison.get("source_only") or ()),
            "exact_matches": matched,
            "rows_not_matching": disagreed,
            "by_class": dict(counts),
        }

    # ------------------------------------------------------- Arabic 2002 queue
    if arabic_queue:
        counts = arabic_queue.get("counts") or {}
        by_status = counts.get("by_review_status") or {}
        for name, value in by_status.items():
            totals[name] = totals.get(name, 0) + int(value)
        records = arabic_queue.get("records") or ()
        without_page = sum(1 for record in records if record.get("source_page") is None)
        with_candidates = sum(
            1 for record in records if record.get("candidate_dots") is not None
        )
        arabic_batch_counts = _count_by(records, "batch_id")
        summary["queues"]["arabic_2002"] = {
            "queue_size": int(counts.get("queued") or 0),
            "by_review_status": dict(by_status),
            "records_without_source_page": without_page,
            "records_with_candidate_dots": with_candidates,
            "ocr_used": False,
            "dataset_state": _count_by(records, "dataset_state"),
            "batches": [
                {
                    "batch_id": batch.get("batch_id"),
                    "title": batch.get("title"),
                    "pages": batch.get("pages"),
                    "count": int(arabic_batch_counts.get(str(batch.get("batch_id")), 0)),
                }
                for batch in arabic_queue.get("batches") or ()
            ],
        }
        summary["missing_source_locations"]["arabic_2002"] = without_page

    if page_index:
        page_totals = page_index.get("totals") or {}
        summary["queues"]["arabic_2002_pages"] = {
            "pages": int(page_index.get("page_count") or 0),
            "authority": page_index.get("source_authority"),
            "braille_table_pages": int(page_totals.get("braille_tables") or 0),
            "explanation_pages": int(page_totals.get("arabic_text_explanation") or 0),
            "pages_needing_visual_review": int(page_totals.get("visual_review_required") or 0),
            "pages_still_unclassified": sum(
                1 for page in page_index.get("pages") or ()
                if page.get("content_type") == "unclassified"
            ),
            "ocr_used": False,
        }

    summary["review_status_totals"] = totals
    return summary


def _count_by(records: Sequence[Mapping[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        value = str(record.get(key))
        counts[value] = counts.get(value, 0) + 1
    return counts


def _print_review(
    report: Mapping[str, Any], dataset_totals: Mapping[str, int] | None = None
) -> None:
    """Render the review-phase picture, keeping status names as words."""
    print("REVIEW QUEUES")
    print("=" * 72)
    workpapers = report.get("workpapers") or {}
    missing = sorted(name for name, present in workpapers.items() if not present)
    if missing:
        print(f"  workpapers missing : {', '.join(missing)}")
        print("    (run scripts/review_ueb.py and scripts/review_arabic_2002.py)")

    # The one-number summary a reader of the whole pipeline wants: how far has
    # each decision travelled?  The log is the record of human decisions; the
    # dataset totals are how many of those decisions became ``VERIFIED`` rows.
    # "Approved but not promoted" is the gap the explicit promotion step exists
    # for, and when it is the whole story the report says so plainly rather
    # than implying nothing is missing.
    print()
    print("  VERIFICATION PIPELINE")
    log = ReviewLog.load(REPO_ROOT / "source_material" / "review" / RECORDS_FILENAME)
    decision_totals = log.counts()
    decided = sum(
        int(decision_totals[name] or 0)
        for name in ("APPROVE", "REJECT", "NEEDS_REVIEW", "CONFLICTING")
    )
    print(f"    human decisions on record: {decided:4} "
          "(source_material/review/review_records.json)")
    for decision in ("APPROVE", "REJECT", "NEEDS_REVIEW", "CONFLICTING"):
        print(f"      {decision:16} {int(decision_totals[decision] or 0):4}")
    if dataset_totals is not None:
        verified = int(dataset_totals.get("verified") or 0)
        approved = int(decision_totals["APPROVE"] or 0)
        print(f"    mappings VERIFIED:          {verified:4} (promoted via promote_verified.py)")
        print(f"    approved but not promoted:  {max(approved - verified, 0):4}")
    if not decided:
        print("    no human has reviewed a mapping yet - every mapping still "
              "waits on a person, across both standards")

    print("  REVIEW STATUS TOTALS")
    totals = report.get("review_status_totals") or {}
    # Every status is printed, including the zeros.  A status that is absent
    # because nothing reached it and a status that is absent because it was
    # never counted look identical on paper, and "VERIFIED 0" is the single
    # most important line in this report.
    for name in REVIEW_STATUS_ORDER:
        print(f"    {name:32} {int(totals.get(name) or 0):4}")
    for name, value in sorted(totals.items()):
        if name not in REVIEW_STATUS_ORDER:
            print(f"    {name:32} {int(value or 0):4}")
    if len({name for name in totals if int(totals[name] or 0)}) > 1:
        # Two queues share some status names, so a total can be a sum across
        # standards.  Say so rather than letting a reader assume otherwise.
        print("    (statuses are summed across standards; both queues are counted)")
    if dataset_totals is not None:
        # Three statuses named in the specification are dataset states rather
        # than queue states, so no queue builder ever writes them.  Print them
        # here anyway with the real numbers, because a reader asking "what
        # became of PROVISIONAL?" should not have to assemble the answer from
        # two sections of the same report.
        print()
        print("  DATASET STATES (same vocabulary, counted on entries not on rows)")
        for label in ("PROVISIONAL", "PLACEHOLDER", "DEPRECATED"):
            print(f"    {label:32} {int(dataset_totals.get(label.lower()) or 0):4}")

    for standard in ("ueb", "arabic_2002"):
        block = (report.get("queues") or {}).get(standard)
        if not block:
            continue
        print()
        if standard == "ueb":
            print(f"  UEB REVIEW QUEUE ({block['queue_size']} queued, "
                  f"{block['excluded_no_verifiable_source']} excluded: no verifiable source)")
            print(f"    source-backed candidates   {block['source_backed_candidates']:4}")
            print(f"    without source location    {block['records_without_source_location']:4}")
        else:
            print(f"  ARABIC 2002 REVIEW QUEUE ({block['queue_size']} queued, ocr used: no)")
            print(f"    without source page        {block['records_without_source_page']:4}")
            print(f"    with candidate dots        {block['records_with_candidate_dots']:4}")
            states = block.get("dataset_state") or {}
            for state, count in sorted(states.items()):
                print(f"    dataset state {state:26} {count:4}")

    extraction = (report.get("queues") or {}).get("ueb_extraction")
    if extraction:
        print()
        print(f"  UEB EXTRACTION REVIEW ({extraction['records']} records, "
              f"{extraction['unparsed']} unparsed, re-extraction "
              f"{extraction['reextraction_check']})")
        for name in QA_CLASSES:
            print(f"    {name:32} {int((extraction['by_class'] or {}).get(name) or 0):4}")
        print(f"    unresolved records         {extraction['unresolved_records']:4}")
        for label in extraction.get("section_labels_uncorroborated") or ():
            print(f"    section label not in source: {label!r}")
        for label in extraction.get("section_labels_not_checked") or ():
            print(f"    section label not checked   : {label!r}")

    comparison = (report.get("queues") or {}).get("ueb_source_comparison")
    if comparison:
        print()
        print(f"  UEB SOURCE COMPARISON ({comparison['project_rows']} project rows, "
              f"{comparison['source_only_rows']} source-only)")
        for name in COMPARISON_CLASSES:
            count = int((comparison.get("by_class") or {}).get(name) or 0)
            print(f"    {name:32} {count:4}")

    pages = (report.get("queues") or {}).get("arabic_2002_pages")
    if pages:
        print()
        print(f"  ARABIC 2002 PAGES ({pages['pages']} pages, authority "
              f"{pages['authority']}, ocr used: no)")
        print(f"    braille table pages        {pages['braille_table_pages']:4}")
        print(f"    explanation pages          {pages['explanation_pages']:4}")
        print(f"    needing visual review      {pages['pages_needing_visual_review']:4}")
        print(f"    still unclassified         {pages['pages_still_unclassified']:4}")

    for standard in ("ueb", "arabic_2002"):
        block = (report.get("queues") or {}).get(standard)
        if not block:
            continue
        print()
        print(f"  {standard.upper()} BATCHES")
        for batch in block.get("batches") or ():
            print(f"    {batch['batch_id']:16} {int(batch['count'] or 0):4}  {batch['title']}")



def build_report(registry: StandardRegistry, only: str | None = None) -> dict:
    """Validate every dataset and assemble the machine-readable report."""
    reports: list[ValidationReport] = []
    for standard_id in registry.standard_ids():
        if only and standard_id != only:
            continue
        standard = registry.try_standard_for(
            next(
                (lang for lang, b in registry.languages().items() if b.standard_id == standard_id),
                standard_id,
            )
        )
        report = registry.validate(standard_id)
        payload = report.describe()
        payload["name"] = standard.name if standard else standard_id
        payload["language"] = standard.language if standard else ""
        payload["may_teach_officially"] = bool(standard and standard.can_teach_officially)
        payload["official_total"] = (
            sum(1 for entry in standard.iter_entries() if entry.is_official) if standard else 0
        )
        reports.append(report)
        if standard is None:
            payload["load_error"] = "dataset could not be loaded"
    return {
        "generated_by": "scripts/standards_report.py",
        "standards": [dict(report.describe()) for report in reports],
        "totals": _totals(reports),
    }


def _totals(reports: list[ValidationReport]) -> dict:
    """Dataset-wide totals across every standard."""
    by_status = {status: 0 for status in Verification.ALL}
    entries = 0
    invalid = incomplete = notices = 0
    conflicts = 0
    missing_source = 0
    for report in reports:
        entries += report.total_entries
        conflicts += len(report.conflicts)
        missing_source += report.missing_source_count()
        invalid += len(report.invalid)
        incomplete += len(report.incomplete)
        notices += len(report.notices)
        for status, count in report.by_status.items():
            by_status[status] += count
    return {
        "standards": len(reports),
        "entries": entries,
        "by_status": by_status,
        "invalid": invalid,
        "incomplete": incomplete,
        "notices": notices,
        "conflicts": conflicts,
        "missing_source_metadata": missing_source,
        "valid": invalid == 0,
    }


def _print_human(report: ValidationReport, verbose: bool) -> None:
    """Render one dataset's report."""
    print(f"{report.standard}")
    total = report.total_entries
    print(f"  entries        : {total}")
    print(f"  tables         : {', '.join(report.tables) or '(none)'}")
    for status in Verification.ALL:
        count = report.by_status.get(status, 0)
        share = (count / total * 100) if total else 0.0
        marker = "  " if status == Verification.VERIFIED else "  "
        print(f"  {marker}{status:20} {count:4}  {share:5.1f}%")
    if report.by_category:
        print("  by category    : " + ", ".join(
            f"{name}={count}" for name, count in sorted(report.by_category.items())
        ))
    if report.by_level:
        print("  by level       : " + ", ".join(
            f"{name}={count}" for name, count in sorted(report.by_level.items())
        ))
    print(f"  missing source : {report.missing_source_count()}")
    print(f"  conflicts      : {len(report.conflicts)}")

    if report.conflicts:
        print("  conflicts (both candidates kept; nothing chosen automatically):")
        shown = report.conflicts if verbose else report.conflicts[:_TOP_N]
        for conflict in shown:
            print(f"    - {conflict.symbol}: {' | '.join(conflict.candidates)}")
            if conflict.source_ids:
                print(f"      sources: {', '.join(conflict.source_ids)}")
        if not verbose and len(report.conflicts) > _TOP_N:
            print(f"    ... {len(report.conflicts) - _TOP_N} more (use --verbose)")

    for severity in Severity.ALL:
        issues = report.by_severity(severity)
        if not issues:
            continue
        print(f"  {severity} ({len(issues)}):")
        grouped: dict[str, list] = {}
        for issue in issues:
            grouped.setdefault(issue.code, []).append(issue)
        for code, items in sorted(grouped.items()):
            if verbose:
                for issue in items:
                    print(f"    - {issue.message}  [{issue.location()}]")
            else:
                print(f"    - {code} x{len(items)}: {items[0].message}")
                if len(items) > 1:
                    print(f"      (+{len(items) - 1} more; use --verbose)")


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python scripts/standards_report.py``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument("--verbose", "-v", action="store_true", help="list every finding")
    parser.add_argument("--standard", "-s", default=None, help="limit to one dataset id")
    parser.add_argument(
        "--no-review", action="store_true",
        help="skip the review-queue section (validates datasets only)",
    )
    args = parser.parse_args(argv)

    try:
        paths = get_paths()
    except ConfigurationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    registry = StandardRegistry(paths.standards_dir)
    if not registry.standard_ids():
        print(f"error: no standards found in {paths.standards_dir}", file=sys.stderr)
        return 2

    reports = [
        registry.validate(standard_id)
        for standard_id in registry.standard_ids()
        if not args.standard or standard_id == args.standard
    ]
    if not reports:
        print(f"error: no dataset named {args.standard!r}", file=sys.stderr)
        return 2

    if args.json:
        payload = {
            "standards": [report.describe() for report in reports],
            "totals": _totals(reports),
        }
        if not args.no_review:
            payload["review"] = build_review_report()
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for report in reports:
            _print_human(report, args.verbose)
            print()
        totals = _totals(reports)
        print(
            f"TOTAL: {totals['entries']} entries across {totals['standards']} standard(s); "
            f"verified={totals['by_status'][Verification.VERIFIED]} "
            f"provisional={totals['by_status'][Verification.PROVISIONAL]} "
            f"placeholder={totals['by_status'][Verification.PLACEHOLDER]} "
            f"conflicting={totals['by_status'][Verification.CONFLICTING]} "
            f"deprecated={totals['by_status'][Verification.DEPRECATED]}"
        )
        print(
            f"findings: invalid={totals['invalid']} incomplete={totals['incomplete']} "
            f"notices={totals['notices']} conflicts={totals['conflicts']}"
        )
        if not args.no_review:
            print()
            by_status_name = {
                str(name): int(value)
                for name, value in (totals["by_status"] or {}).items()
            }
            _print_review(build_review_report(), by_status_name)
        if totals["invalid"]:
            print()
            print("RESULT: INVALID - structural errors must be fixed before shipping")
        else:
            print()
            print("RESULT: valid-but-incomplete - safe to ship, not safe to teach as official")

    # Invalid findings fail the gate; incomplete ones do not.
    return 1 if any(report.invalid for report in reports) else 0


if __name__ == "__main__":  # pragma: no cover - script entry point
    raise SystemExit(main())
