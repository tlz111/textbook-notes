#!/usr/bin/env python3
"""Inspect a textbook PDF: page count, outline, and text for a page range."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from pypdf import PdfReader


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=None)
    parser.add_argument("--max-chars", type=int, default=16000)
    parser.add_argument("--outline", type=int, default=1)
    return parser.parse_args()


def outline_entries(reader: PdfReader, include_outline: bool) -> list[dict[str, Any]]:
    if not include_outline:
        return []

    entries: list[dict[str, Any]] = []

    def walk(items: Any, depth: int) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if isinstance(item, list):
                walk(item, depth + 1)
                continue
            if len(entries) >= 300:
                return
            try:
                title = str(item.title).strip()
                page = reader.get_destination_page_number(item) + 1
            except Exception:
                continue
            if not title:
                continue
            entries.append({"title": title, "page": page, "depth": depth})

    try:
        walk(reader.outline, 1)
    except Exception:
        return []
    return entries


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args()
    reader = PdfReader(args.input)
    page_count = len(reader.pages)
    if page_count == 0:
        raise ValueError("the PDF has no pages")

    start = max(1, int(args.start))
    end = page_count if args.end is None else int(args.end)
    end = min(end, page_count)
    if end < start:
        raise ValueError(f"invalid page range: {start}-{end}")

    remaining = max(0, int(args.max_chars))
    pages: list[dict[str, Any]] = []
    truncated = False
    has_text = False

    for page_number in range(start, end + 1):
        try:
            text = reader.pages[page_number - 1].extract_text() or ""
        except Exception as exc:  # A single damaged page should not hide the rest.
            text = ""
            print(
                f"warning: could not extract page {page_number}: {exc}",
                file=sys.stderr,
            )
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if text:
            has_text = True
        if len(text) > remaining:
            text = text[:remaining]
            truncated = True
        remaining -= len(text)
        pages.append({"page": page_number, "chars": len(text), "text": text})
        if remaining <= 0:
            if page_number < end:
                truncated = True
            break

    if has_text:
        message = (
            "Extracted text for the requested pages. Verify the printed page "
            "header against the section title before relying on page numbers."
        )
    else:
        message = (
            "No extractable text on the requested pages. The PDF is probably "
            "scanned; use textbook_pdf_render to inspect the page images."
        )

    payload = {
        "pageCount": page_count,
        "outline": outline_entries(reader, bool(args.outline)),
        "pages": pages,
        "hasText": has_text,
        "truncated": truncated,
        "message": message,
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"textbook_pdf: {exc}", file=sys.stderr)
        raise SystemExit(1)
