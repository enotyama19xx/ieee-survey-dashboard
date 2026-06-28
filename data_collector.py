#!/usr/bin/env python3
"""Collect IEEE Transaction papers from RSS feeds, summarize with Gemini, and store in SQLite."""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Callable

from ai_processor import GeminiProcessor
from config import JOURNALS, STATUS_UNREAD
from database import get_connection, get_paper_by_id, init_db, insert_paper, update_paper, update_paper_keywords, url_exists
from ieee_client import document_id_from_url, enrich_paper_metadata
from rss_fetcher import ProgressCallback, enrich_metadata, fetch_all_feeds

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("data_collector")


def collect_and_process(
    limit: int | None = None,
    journal_names: list[str] | None = None,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, int]:
    """Fetch latest-issue RSS feeds and persist metadata to the database."""
    init_db()
    stats = {"fetched": 0, "skipped_existing": 0, "saved": 0, "failed": 0}

    target_journals = JOURNALS
    if journal_names:
        name_set = set(journal_names)
        target_journals = [journal for journal in JOURNALS if journal["name"] in name_set]

    if progress_callback:
        progress_callback("RSS フィードを取得中（最新号のみ）...")

    papers = fetch_all_feeds(journals=target_journals, latest_issue_only=True)
    stats["fetched"] = len(papers)
    logger.info("Fetched %d papers from latest issues.", len(papers))

    processed = 0
    for index, paper in enumerate(papers, start=1):
        if limit is not None and processed >= limit:
            break

        if url_exists(paper.url):
            stats["skipped_existing"] += 1
            continue

        try:
            if progress_callback:
                progress_callback(
                    f"[{index}/{len(papers)}] メタデータ取得: {paper.title[:60]}..."
                )

            enriched = enrich_metadata(paper)
            record = {
                "url": enriched.url,
                "title": enriched.title,
                "authors": enriched.authors,
                "abstract_en": enriched.abstract_en,
                "keywords": enriched.keywords,
                "journal": enriched.journal,
                "published_date": enriched.published_date,
                "volume": enriched.volume,
                "issue": enriched.issue,
                "status": STATUS_UNREAD,
                "japanese_translation": "",
                "japanese_summary": "",
            }

            insert_paper(record)
            stats["saved"] += 1
            processed += 1
            logger.info("Saved: %s", enriched.title[:80])

        except Exception as exc:
            stats["failed"] += 1
            logger.error("Failed to process '%s': %s", paper.title[:80], exc)

    if progress_callback:
        progress_callback(
            f"完了: 取得 {stats['fetched']} / 新規保存 {stats['saved']} / "
            f"スキップ {stats['skipped_existing']} / 失敗 {stats['failed']}"
        )

    return stats


def run_ai_for_paper(paper_id: int, force: bool = False) -> dict[str, str]:
    """Generate Japanese translation and summary for a single paper."""
    paper = get_paper_by_id(paper_id)
    if not paper:
        raise ValueError(f"論文 ID {paper_id} が見つかりません。")

    abstract = (paper.get("abstract_en") or "").strip()
    if not abstract:
        raise ValueError("英語アブストラクトがないため AI 処理できません。")

    has_translation = bool((paper.get("japanese_translation") or "").strip())
    has_summary = bool((paper.get("japanese_summary") or "").strip())
    if has_translation and has_summary and not force:
        return {
            "japanese_translation": paper["japanese_translation"],
            "japanese_summary": paper["japanese_summary"],
        }

    processor = GeminiProcessor()
    logger.info("AI processing: %s", paper["title"][:80])
    result = processor.process_abstract(abstract)
    update_paper(paper_id, result)
    return result


def backfill_keywords() -> dict[str, int]:
    """Update keywords for existing papers that were saved without them."""
    init_db()
    stats = {"checked": 0, "updated": 0, "failed": 0}

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, url, keywords FROM papers WHERE keywords IS NULL OR keywords = ''"
        ).fetchall()

    for row in rows:
        stats["checked"] += 1
        document_id = document_id_from_url(row["url"])
        if not document_id:
            continue
        try:
            keywords = enrich_paper_metadata(document_id).get("keywords", "")
            if keywords:
                update_paper_keywords(row["id"], keywords)
                stats["updated"] += 1
                logger.info("Keywords updated: %s", row["url"])
        except Exception as exc:
            stats["failed"] += 1
            logger.error("Keyword backfill failed for %s: %s", row["url"], exc)

    return stats


def refresh_existing_papers() -> dict[str, int]:
    """Refresh metadata (abstract, keywords) for papers already in the database."""
    init_db()
    stats = {"checked": 0, "updated": 0, "failed": 0}

    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM papers ORDER BY id").fetchall()

    for row in rows:
        stats["checked"] += 1
        paper_id = row["id"]
        url = row["url"]
        document_id = document_id_from_url(url)
        if not document_id:
            stats["failed"] += 1
            continue

        try:
            enriched = enrich_paper_metadata(document_id)
            updates: dict[str, str] = {}

            abstract = enriched.get("abstract") or row["abstract_en"] or ""
            keywords = enriched.get("keywords") or row["keywords"] or ""
            if abstract:
                updates["abstract_en"] = abstract
            if keywords:
                updates["keywords"] = keywords

            if updates:
                update_paper(paper_id, updates)
                stats["updated"] += 1
                logger.info("Updated: %s", row["title"][:80])
        except Exception as exc:
            stats["failed"] += 1
            logger.error("Refresh failed for '%s': %s", row["title"][:80], exc)

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect IEEE Transaction papers (metadata only; AI is on-demand via app)."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of NEW papers to process in this run.",
    )
    parser.add_argument(
        "--backfill-keywords",
        action="store_true",
        help="Fetch and update missing keywords for papers already in the database.",
    )
    parser.add_argument(
        "--refresh-existing",
        action="store_true",
        help="Update metadata for papers already in the database.",
    )
    parser.add_argument(
        "--ai-paper-id",
        type=int,
        default=None,
        help="Run AI translation/summary for a specific paper ID.",
    )
    parser.add_argument(
        "--force-ai",
        action="store_true",
        help="Regenerate AI content even if it already exists (use with --ai-paper-id).",
    )
    args = parser.parse_args()

    try:
        if args.backfill_keywords:
            stats = backfill_keywords()
            logger.info(
                "Keyword backfill done. checked=%d updated=%d failed=%d",
                stats["checked"],
                stats["updated"],
                stats["failed"],
            )
            return
        if args.refresh_existing:
            stats = refresh_existing_papers()
            logger.info(
                "Refresh done. checked=%d updated=%d failed=%d",
                stats["checked"],
                stats["updated"],
                stats["failed"],
            )
            return
        if args.ai_paper_id is not None:
            init_db()
            run_ai_for_paper(args.ai_paper_id, force=args.force_ai)
            logger.info("AI processing completed for paper ID %d", args.ai_paper_id)
            return
        stats = collect_and_process(limit=args.limit)
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
        sys.exit(130)
    except (ValueError, RuntimeError) as exc:
        logger.error("%s", exc)
        sys.exit(1)

    logger.info(
        "Done. fetched=%d skipped_existing=%d saved=%d failed=%d",
        stats["fetched"],
        stats["skipped_existing"],
        stats["saved"],
        stats["failed"],
    )


if __name__ == "__main__":
    main()
