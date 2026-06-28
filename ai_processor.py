"""Gemini API integration for translation and structured summarization."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

from google import genai

from config import GEMINI_MODEL, GEMINI_MODEL_FALLBACKS

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 2


def _unique_models(*models: str) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for model in models:
        name = model.strip()
        if name and name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def _is_model_not_found_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return "404" in message or "not found" in message or "no longer available" in message


def _is_transient_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(
        token in message
        for token in ("429", "503", "500", "quota", "rate", "timeout", "unavailable")
    )


class GeminiProcessor:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise ValueError(
                "GEMINI_API_KEY environment variable is not set. "
                "Obtain a key from Google AI Studio and export it before running."
            )

        primary = model or os.getenv("GEMINI_MODEL") or GEMINI_MODEL
        self.model_candidates = _unique_models(primary, *GEMINI_MODEL_FALLBACKS)
        self.client = genai.Client(api_key=key)
        self.active_model = self.model_candidates[0]
        logger.info("Gemini models to try: %s", ", ".join(self.model_candidates))

    def _generate(self, prompt: str) -> str:
        last_error: Exception | None = None

        for model_name in self.model_candidates:
            for attempt in range(1, MAX_RETRIES + 1):
                try:
                    response = self.client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                    )
                    text = (response.text or "").strip()
                    if not text:
                        raise RuntimeError("Gemini returned an empty response.")

                    if model_name != self.active_model:
                        logger.warning(
                            "Primary model '%s' unavailable; using fallback '%s'.",
                            self.active_model,
                            model_name,
                        )
                    self.active_model = model_name
                    return text

                except Exception as exc:
                    last_error = exc

                    if _is_model_not_found_error(exc):
                        logger.warning(
                            "Model '%s' is unavailable: %s",
                            model_name,
                            exc,
                        )
                        break

                    if _is_transient_error(exc) and attempt < MAX_RETRIES:
                        logger.warning(
                            "Gemini transient error on %s (attempt %d/%d): %s",
                            model_name,
                            attempt,
                            MAX_RETRIES,
                            exc,
                        )
                        time.sleep(RETRY_DELAY_SECONDS * attempt)
                        continue

                    logger.error("Gemini API error on %s: %s", model_name, exc)
                    break

        models = ", ".join(self.model_candidates)
        raise RuntimeError(
            f"Gemini API call failed for all configured models ({models}): {last_error}. "
            "Set GEMINI_MODEL to a model available for your API key. "
            "See https://ai.google.dev/gemini-api/docs/models"
        )

    def translate_abstract(self, abstract_en: str) -> str:
        prompt = (
            "You are a professional technical translator specializing in "
            "power electronics and motor drives.\n\n"
            "Translate the following English abstract into accurate, natural Japanese. "
            "Preserve technical terminology. Output ONLY the Japanese translation "
            "without commentary.\n\n"
            f"Abstract:\n{abstract_en}"
        )
        return self._generate(prompt)

    def summarize_abstract(self, abstract_en: str) -> str:
        prompt = (
            "You are a researcher surveying IEEE papers in motor drives and power electronics.\n\n"
            "Read the English abstract below and produce a concise Japanese bullet-point summary "
            "with exactly these three sections:\n"
            "【背景・課題】\n"
            "- (bullet points)\n\n"
            "【提案手法】\n"
            "- (bullet points)\n\n"
            "【結果・新規性】\n"
            "- (bullet points)\n\n"
            "Use 2-4 bullet points per section. Output ONLY the formatted summary in Japanese.\n\n"
            f"Abstract:\n{abstract_en}"
        )
        return self._generate(prompt)

    def process_abstract(self, abstract_en: str) -> dict[str, str]:
        translation = self.translate_abstract(abstract_en)
        summary = self.summarize_abstract(abstract_en)
        return {
            "japanese_translation": translation,
            "japanese_summary": summary,
        }


def extract_json_object(text: str) -> dict[str, Any]:
    """Best-effort JSON extraction when model wraps output in markdown."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    return json.loads(text)
