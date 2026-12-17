"""Typographie française, rule-based, 0 appel API."""
from __future__ import annotations

import re

NBSP = "\u00a0"


def strip_markdown(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"`{1,3}([^`]*)`{1,3}", r"\1", text)
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.M)
    return text


def fix(text: str) -> str:
    text = strip_markdown(text)
    text = re.sub(r"[ \t]+([;:!?%»])", NBSP + r"\1", text)
    text = re.sub(r"«[ \t]+", "«" + NBSP, text)
    text = re.sub(r"([;:!?])(?=[A-Za-zÀ-ÿ])", r"\1 ", text)
    text = re.sub(r"[ ]{2,}", " ", text)
    return text
