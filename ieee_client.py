"""IEEE Xplore REST client for supplemental metadata (abstract, keywords)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
import re
from typing import Any

from config import USER_AGENT

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 20


def _request_json(url: str, referer: str) -> dict[str, Any]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Referer": referer,
    }
    request = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def _extract_keywords(data: dict[str, Any]) -> str:
    keywords: list[str] = []

    raw = data.get("keywords")
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                keywords.append(item)
            elif isinstance(item, dict):
                # IEEE Xplore format: {"type": "IEEE Keywords", "kwd": ["Rotors", ...]}
                kwd_list = item.get("kwd")
                if isinstance(kwd_list, list):
                    keywords.extend(str(k) for k in kwd_list if k)
                else:
                    value = (
                        item.get("keyword")
                        or item.get("name")
                        or item.get("value")
                        or item.get("term")
                    )
                    if value:
                        keywords.append(str(value))
    elif isinstance(raw, str) and raw.strip():
        keywords.append(raw.strip())

    ieee_terms = data.get("ieeeTerms")
    if isinstance(ieee_terms, list):
        for item in ieee_terms:
            if isinstance(item, dict):
                value = item.get("term") or item.get("name")
                if value:
                    keywords.append(str(value))

    author_terms = data.get("authorTerms")
    if isinstance(author_terms, list):
        for item in author_terms:
            if isinstance(item, dict):
                value = item.get("term") or item.get("name")
                if value:
                    keywords.append(str(value))

    # Deduplicate while preserving order.
    seen: set[str] = set()
    unique: list[str] = []
    for keyword in keywords:
        normalized = keyword.strip()
        if normalized and normalized.lower() not in seen:
            seen.add(normalized.lower())
            unique.append(normalized)
    return ", ".join(unique)


def enrich_paper_metadata(document_id: str) -> dict[str, str]:
    """Return supplemental abstract/keywords/authors for a document ID."""
    referer = f"https://ieeexplore.ieee.org/document/{document_id}"
    result: dict[str, str] = {"abstract": "", "keywords": "", "authors": ""}

    try:
        abstract_data = _request_json(
            f"https://ieeexplore.ieee.org/rest/document/{document_id}/abstract",
            referer,
        )
        abstract = abstract_data.get("abstract")
        if isinstance(abstract, str) and abstract.strip():
            result["abstract"] = abstract.strip()
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError) as exc:
        logger.debug("Abstract fetch failed for %s: %s", document_id, exc)

    try:
        keyword_data = _request_json(
            f"https://ieeexplore.ieee.org/rest/document/{document_id}/keywords",
            referer,
        )
        keywords = _extract_keywords(keyword_data)
        if keywords:
            result["keywords"] = keywords
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError) as exc:
        logger.debug("Keyword fetch failed for %s: %s", document_id, exc)

    return result


def document_id_from_url(url: str) -> str | None:
    match = re.search(r"/document/(\d+)", url or "")
    return match.group(1) if match else None


def fetch_keywords_for_url(url: str) -> str:
    document_id = document_id_from_url(url)
    if not document_id:
        return ""
    return enrich_paper_metadata(document_id).get("keywords", "")
