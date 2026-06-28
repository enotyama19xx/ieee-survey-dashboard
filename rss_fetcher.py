"""Fetch and parse IEEE Xplore RSS feeds."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, Callable

import feedparser

from config import JOURNALS, SKIP_TITLE_KEYWORDS, USER_AGENT
from ieee_client import enrich_paper_metadata

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str], None]


@dataclass
class PaperMetadata:
    title: str
    authors: str
    abstract_en: str
    keywords: str
    url: str
    journal: str
    published_date: str
    volume: str = ""
    issue: str = ""


def _normalize_url(url: str) -> str:
    return url.strip().replace("http://", "https://")


def _parse_published_date(entry: dict[str, Any]) -> str:
    if entry.get("published"):
        try:
            return parsedate_to_datetime(entry["published"]).date().isoformat()
        except (TypeError, ValueError):
            pass

    pubyear = entry.get("pubyear")
    if pubyear:
        return f"{pubyear}-01-01"
    return ""


def _parse_issue(entry: dict[str, Any]) -> tuple[int, int] | None:
    try:
        volume = int(str(entry.get("volume")).strip())
        issue = int(str(entry.get("issue")).strip())
        return volume, issue
    except (TypeError, ValueError, AttributeError):
        return None


def _find_latest_issue(entries: list[Any]) -> tuple[int, int] | None:
    issues = [_parse_issue(entry) for entry in entries]
    valid = [issue for issue in issues if issue is not None]
    if not valid:
        return None
    return max(valid)


def _extract_authors(entry: dict[str, Any]) -> str:
    authors = entry.get("authors")
    if isinstance(authors, str) and authors.strip():
        return authors.replace(";", ", ").strip(", ")
    if hasattr(entry, "authors") and entry.authors:
        names = []
        for author in entry.authors:
            if isinstance(author, dict):
                names.append(author.get("name", ""))
            else:
                names.append(str(author))
        return ", ".join(name for name in names if name)
    return entry.get("author", "") or ""


def _is_valid_paper(title: str, abstract: str) -> bool:
    if not title or not title.strip():
        return False

    title_lower = title.lower()
    if any(keyword in title_lower for keyword in SKIP_TITLE_KEYWORDS):
        return False

    if not abstract or abstract.strip().lower() in {"null", "none", "n/a"}:
        return False

    if len(abstract.strip()) < 80:
        return False

    return True


def _entry_to_metadata(
    entry: dict[str, Any],
    journal_name: str,
    latest_issue: tuple[int, int] | None,
) -> PaperMetadata | None:
    if latest_issue is not None:
        entry_issue = _parse_issue(entry)
        if entry_issue != latest_issue:
            return None

    title = (entry.get("title") or "").strip()
    abstract = (entry.get("description") or entry.get("summary") or "").strip()
    url = _normalize_url(entry.get("link") or entry.get("id") or "")

    if not url or not _is_valid_paper(title, abstract):
        return None

    volume = str(entry.get("volume") or "").strip()
    issue = str(entry.get("issue") or "").strip()

    return PaperMetadata(
        title=title,
        authors=_extract_authors(entry),
        abstract_en=abstract,
        keywords="",
        url=url,
        journal=journal_name,
        published_date=_parse_published_date(entry),
        volume=volume,
        issue=issue,
    )


def fetch_journal_feed(
    journal: dict[str, str],
    latest_issue_only: bool = True,
) -> list[PaperMetadata]:
    journal_name = journal["name"]
    rss_url = journal["rss_url"]
    logger.info("Fetching RSS feed: %s", journal_name)

    try:
        feed = feedparser.parse(rss_url, request_headers={"User-Agent": USER_AGENT})
    except Exception as exc:
        logger.error("Failed to parse RSS feed for %s: %s", journal_name, exc)
        return []

    if getattr(feed, "bozo", False) and not feed.entries:
        logger.error(
            "RSS feed error for %s: %s",
            journal_name,
            getattr(feed, "bozo_exception", "unknown error"),
        )
        return []

    latest_issue = _find_latest_issue(feed.entries) if latest_issue_only else None
    if latest_issue_only and latest_issue is None:
        logger.warning("Could not determine latest issue for %s", journal_name)
        return []

    papers: list[PaperMetadata] = []
    for entry in feed.entries:
        metadata = _entry_to_metadata(entry, journal_name, latest_issue)
        if metadata:
            papers.append(metadata)

    if latest_issue:
        logger.info(
            "Parsed %d papers from %s (Vol.%d No.%d)",
            len(papers),
            journal_name,
            latest_issue[0],
            latest_issue[1],
        )
    else:
        logger.info("Parsed %d candidate papers from %s", len(papers), journal_name)
    return papers


def fetch_all_feeds(
    journals: list[dict[str, str]] | None = None,
    latest_issue_only: bool = True,
) -> list[PaperMetadata]:
    target_journals = journals or JOURNALS
    all_papers: list[PaperMetadata] = []
    for journal in target_journals:
        try:
            all_papers.extend(
                fetch_journal_feed(journal, latest_issue_only=latest_issue_only)
            )
        except Exception as exc:
            logger.error("Unexpected error while fetching %s: %s", journal["name"], exc)
    return all_papers


def enrich_metadata(paper: PaperMetadata) -> PaperMetadata:
    """Fetch full abstract and keywords from IEEE when RSS data is incomplete."""
    doc_id_match = re.search(r"/document/(\d+)", paper.url)
    if not doc_id_match:
        return paper

    try:
        enriched = enrich_paper_metadata(doc_id_match.group(1))
    except Exception as exc:
        logger.warning("Metadata enrichment failed for %s: %s", paper.url, exc)
        return paper

    abstract = enriched.get("abstract") or paper.abstract_en
    keywords = enriched.get("keywords") or paper.keywords
    authors = enriched.get("authors") or paper.authors

    return PaperMetadata(
        title=paper.title,
        authors=authors,
        abstract_en=abstract,
        keywords=keywords,
        url=paper.url,
        journal=paper.journal,
        published_date=paper.published_date,
        volume=paper.volume,
        issue=paper.issue,
    )
