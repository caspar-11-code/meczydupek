"""Atlassian Document Format <-> zwykły tekst."""

from __future__ import annotations

from typing import Any


def text_to_adf(text: str) -> dict[str, Any]:
    """Każda linia tekstu to osobny akapit."""
    paragraphs: list[dict[str, Any]] = []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        if line:
            paragraphs.append({"type": "paragraph", "content": [{"type": "text", "text": line}]})
        else:
            paragraphs.append({"type": "paragraph"})
    return {"type": "doc", "version": 1, "content": paragraphs}


_BLOCKS = {"paragraph", "heading", "listItem", "codeBlock", "blockquote", "rule", "panel", "tableRow"}


def adf_to_text(node: Any) -> str:
    if not node:
        return ""
    if isinstance(node, str):
        return node
    parts: list[str] = []
    _walk(node, parts)
    return "".join(parts).strip("\n")


def _walk(node: dict[str, Any], parts: list[str]) -> None:
    kind = node.get("type")
    if kind == "text":
        parts.append(node.get("text", ""))
    elif kind == "hardBreak":
        parts.append("\n")
    elif kind in ("mention", "emoji", "status"):
        parts.append(str(node.get("attrs", {}).get("text", "")))
    elif kind in ("inlineCard", "blockCard"):
        parts.append(str(node.get("attrs", {}).get("url", "")))
    for child in node.get("content", []) or []:
        _walk(child, parts)
    if kind in _BLOCKS:
        parts.append("\n")
