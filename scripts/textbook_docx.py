#!/usr/bin/env python3
"""Build a typeset Word study-notes document from Markdown and LaTeX."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

from omml import latex_to_omml


INK = RGBColor(0x1F, 0x2A, 0x36)
MUTED = RGBColor(0x5B, 0x6B, 0x7F)
HEADING = RGBColor(0x17, 0x32, 0x4D)
ACCENT = RGBColor(0x2F, 0x6B, 0x9A)
RED = RGBColor(0xA9, 0x4A, 0x45)
CODE = RGBColor(0x2D, 0x3B, 0x48)

LATIN_FONT = "Times New Roman"
BODY_FONT = "宋体"
HEADING_FONT = "黑体"
CODE_FONT = "Consolas"

INLINE_PATTERN = re.compile(
    r"(?P<math>\\\((?P<math_tex>(?:.|\n)*?)\\\))"
    r"|(?P<dollar>\$(?P<dollar_tex>(?!\s)(?:.|\n)*?(?<!\s))\$)"
    r"|(?P<bold>\*\*(?P<bold_text>(?:.|\n)*?)\*\*)"
    r"|(?P<italic>(?<!\*)\*(?!\*)(?P<italic_text>(?:.|\n)*?)(?<!\*)\*)"
    r"|(?P<code>`(?P<code_text>[^`]*)`)"
    r"|(?P<link>\[(?P<link_text>[^\]]+)\]\((?P<link_url>[^)]+)\))"
)

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.+)$")
IMAGE_RE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<target>[^)]*)\)\s*$")
RULE_RE = re.compile(r"^\s*(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})\s*$")
FENCE_RE = re.compile(r"^\s*(```+|~~~+)\s*([\w.+-]*)\s*$")
TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--title")
    parser.add_argument("--subtitle")
    return parser.parse_args()


def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            end = index
            break
    if end is None:
        return {}, text
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        meta[key.strip().lower()] = value
    return meta, "\n".join(lines[end + 1 :])


def set_east_asian(style_or_run: Any, font_name: str) -> None:
    element = getattr(style_or_run, "element", None)
    if element is None:
        element = getattr(style_or_run, "_element", None)
    rpr = getattr(element, "rPr", None)
    if rpr is None:
        return
    fonts = rpr.rFonts
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    fonts.set(qn("w:eastAsia"), font_name)


def set_run_east_asian(run: Any, font_name: str) -> None:
    run.font.name = font_name
    paragraph = run._element.getparent()
    while paragraph is not None and paragraph.tag != qn("w:p"):
        paragraph = paragraph.getparent()
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.rFonts
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    fonts.set(qn("w:eastAsia"), font_name)


def shade_cell(cell: Any, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), fill)
    shading.set(qn("w:val"), "clear")


def shade_paragraph(paragraph: Any, fill: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shading = p_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        p_pr.insert_element_before(
            shading,
            "w:tabs",
            "w:suppressAutoHyphens",
            "w:kinsoku",
            "w:wordWrap",
            "w:overflowPunct",
            "w:topLinePunct",
            "w:autoSpaceDE",
            "w:autoSpaceDN",
            "w:bidi",
            "w:adjustRightInd",
            "w:snapToGrid",
            "w:spacing",
            "w:ind",
            "w:contextualSpacing",
            "w:mirrorIndents",
            "w:suppressOverlap",
            "w:jc",
            "w:textDirection",
            "w:textAlignment",
            "w:textboxTightWrap",
            "w:outlineLvl",
            "w:divId",
            "w:cnfStyle",
            "w:rPr",
            "w:sectPr",
            "w:pPrChange",
        )
    shading.set(qn("w:fill"), fill)
    shading.set(qn("w:val"), "clear")


def add_left_border(paragraph: Any, color: str = "2F6B9A", size: int = 18, space: int = 10) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = p_pr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        p_pr.insert_element_before(
            borders,
            "w:shd",
            "w:tabs",
            "w:suppressAutoHyphens",
            "w:kinsoku",
            "w:wordWrap",
            "w:overflowPunct",
            "w:topLinePunct",
            "w:autoSpaceDE",
            "w:autoSpaceDN",
            "w:bidi",
            "w:adjustRightInd",
            "w:snapToGrid",
            "w:spacing",
            "w:ind",
            "w:contextualSpacing",
            "w:mirrorIndents",
            "w:suppressOverlap",
            "w:jc",
            "w:textDirection",
            "w:textAlignment",
            "w:textboxTightWrap",
            "w:outlineLvl",
            "w:divId",
            "w:cnfStyle",
            "w:rPr",
            "w:sectPr",
            "w:pPrChange",
        )
    left = borders.find(qn("w:left"))
    if left is None:
        left = OxmlElement("w:left")
        borders.append(left)
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), str(size))
    left.set(qn("w:space"), str(space))
    left.set(qn("w:color"), color)


def add_bottom_border(paragraph: Any, color: str = "2F6B9A", size: int = 12, space: int = 4) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = p_pr.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        p_pr.insert_element_before(
            borders,
            "w:shd",
            "w:tabs",
            "w:suppressAutoHyphens",
            "w:kinsoku",
            "w:wordWrap",
            "w:overflowPunct",
            "w:topLinePunct",
            "w:autoSpaceDE",
            "w:autoSpaceDN",
            "w:bidi",
            "w:adjustRightInd",
            "w:snapToGrid",
            "w:spacing",
            "w:ind",
            "w:contextualSpacing",
            "w:mirrorIndents",
            "w:suppressOverlap",
            "w:jc",
            "w:textDirection",
            "w:textAlignment",
            "w:textboxTightWrap",
            "w:outlineLvl",
            "w:divId",
            "w:cnfStyle",
            "w:rPr",
            "w:sectPr",
            "w:pPrChange",
        )
    bottom = borders.find(qn("w:bottom"))
    if bottom is None:
        bottom = OxmlElement("w:bottom")
        borders.append(bottom)
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), str(space))
    bottom.set(qn("w:color"), color)


def set_table_borders(table: Any, color: str = "B8C7D6") -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.insert_element_before(
            borders,
            "w:shd",
            "w:tblLayout",
            "w:tblCellMar",
            "w:tblLook",
            "w:tblCaption",
            "w:tblDescription",
            "w:tblPrChange",
        )
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = borders.find(qn(f"w:{side}"))
        if element is None:
            element = OxmlElement(f"w:{side}")
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def add_page_number_footer(section: Any) -> None:
    footer = section.footer
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("第 ")
    run.font.size = Pt(9)
    run.font.color.rgb = MUTED
    add_field(paragraph, "PAGE")
    run = paragraph.add_run(" 页")
    run.font.size = Pt(9)
    run.font.color.rgb = MUTED


def add_field(paragraph: Any, field: str) -> None:
    run_begin = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run_begin._r.append(begin)
    run_instruction = paragraph.add_run()
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = field
    run_instruction._r.append(instruction)
    run_separate = paragraph.add_run()
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    run_separate._r.append(separate)
    run_end = paragraph.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run_end._r.append(end)


def add_header(section: Any, text: str) -> None:
    header = section.header
    paragraph = header.paragraphs[0]
    paragraph.text = ""
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = paragraph.add_run(text)
    run.font.size = Pt(8.5)
    run.font.color.rgb = MUTED
    run.font.name = LATIN_FONT
    set_east_asian(paragraph.style, BODY_FONT)
    add_bottom_border(paragraph, color="D8E0E8", size=4, space=2)


class NotesBuilder:
    def __init__(self, input_path: Path, output_path: Path, title: str | None, subtitle: str | None) -> None:
        self.input_path = input_path
        self.output_path = output_path
        self.raw = input_path.read_text(encoding="utf-8-sig")
        self.meta, self.body = split_front_matter(self.raw)
        self.title = (title or self.meta.get("title") or input_path.stem).strip()
        self.subtitle = (subtitle or self.meta.get("subtitle") or "").strip()
        self.source = self.meta.get("source", "").strip()
        self.document = Document()
        self.warnings: list[str] = []
        self.equation_count = 0
        self.image_count = 0
        self.table_count = 0
        self.heading_count = 0
        self.current_list_counter = 0
        self.last_was_numbered = False
        self.bold_next_display = False
        self._setup_page()
        self._setup_styles()
        self._add_title_block()
        self._setup_header_footer()

    def _setup_page(self) -> None:
        section = self.document.sections[0]
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(1.9)
        section.left_margin = Cm(2.15)
        section.right_margin = Cm(2.15)
        section.header_distance = Cm(1.0)
        section.footer_distance = Cm(1.0)

    def _setup_styles(self) -> None:
        styles = self.document.styles
        normal = styles["Normal"]
        normal.font.name = LATIN_FONT
        normal.font.size = Pt(10.5)
        normal.font.color.rgb = INK
        normal.paragraph_format.line_spacing = 1.38
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(4)
        set_east_asian(normal, BODY_FONT)

        for name, size, before, after in (
            ("Heading 1", 17, 18, 8),
            ("Heading 2", 14, 14, 6),
            ("Heading 3", 12, 10, 4),
            ("Heading 4", 11, 8, 3),
        ):
            style = styles[name]
            style.font.name = LATIN_FONT
            style.font.size = Pt(size)
            style.font.bold = True
            style.font.color.rgb = HEADING
            style.paragraph_format.space_before = Pt(before)
            style.paragraph_format.space_after = Pt(after)
            style.paragraph_format.keep_with_next = True
            style.paragraph_format.line_spacing = 1.2
            set_east_asian(style, HEADING_FONT)

        title_style = styles["Title"]
        title_style.font.name = LATIN_FONT
        title_style.font.size = Pt(23)
        title_style.font.bold = True
        title_style.font.color.rgb = HEADING
        title_style.paragraph_format.space_before = Pt(16)
        title_style.paragraph_format.space_after = Pt(4)
        title_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_east_asian(title_style, HEADING_FONT)
        title_p_pr = title_style.element.get_or_add_pPr()
        title_border = title_p_pr.find(qn("w:pBdr"))
        if title_border is not None:
            title_p_pr.remove(title_border)

        subtitle_style = styles["Subtitle"]
        subtitle_style.font.name = LATIN_FONT
        subtitle_style.font.size = Pt(12)
        subtitle_style.font.italic = False
        subtitle_style.font.color.rgb = MUTED
        subtitle_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        subtitle_style.paragraph_format.space_after = Pt(6)
        set_east_asian(subtitle_style, BODY_FONT)

    def _add_title_block(self) -> None:
        self.document.core_properties.title = self.title
        self.document.core_properties.author = "教材精讲"
        self.document.core_properties.subject = "Textbook study notes generated by DeepSeek Harness"

        self.document.add_paragraph(self.title, style="Title")
        if self.subtitle:
            self.document.add_paragraph(self.subtitle, style="Subtitle")
        if self.source:
            meta = self.document.add_paragraph()
            meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
            meta.paragraph_format.space_after = Pt(12)
            run = meta.add_run(self.source)
            run.font.size = Pt(9)
            run.font.color.rgb = MUTED
        rule = self.document.add_paragraph()
        rule.paragraph_format.space_before = Pt(0)
        rule.paragraph_format.space_after = Pt(14)
        add_bottom_border(rule, color="2F6B9A", size=12, space=6)

    def _setup_header_footer(self) -> None:
        section = self.document.sections[0]
        add_header(section, "教材精讲")
        add_page_number_footer(section)

    def _append_math(self, paragraph: Any, latex: str, display: bool = False, bold: bool = False) -> None:
        local_warnings: list[str] = []
        try:
            xml, tag = latex_to_omml(latex, display=display, warnings=local_warnings, bold=bold)
            paragraph._p.append(parse_xml(xml))
            self.equation_count += 1
            if display and tag:
                run = paragraph.add_run(f"　　（{tag}）")
                run.font.size = Pt(9)
                run.font.color.rgb = MUTED
        except Exception as exc:
            self.warnings.append(f"could not convert equation ({exc}): {latex[:120]}")
            run = paragraph.add_run(latex)
            run.font.name = "Cambria Math"
            run.font.color.rgb = RED
            if bold:
                run.bold = True
        self.warnings.extend(local_warnings)

    def _render_inline(self, paragraph: Any, text: str, bold: bool = False, italic: bool = False) -> None:
        position = 0
        for match in INLINE_PATTERN.finditer(text):
            if match.start() > position:
                run = paragraph.add_run(text[position:match.start()])
                run.bold = bold or None
                run.italic = italic or None
            if match.group("math") is not None:
                self._append_math(paragraph, match.group("math_tex"), display=False, bold=bold)
            elif match.group("dollar") is not None:
                self._append_math(paragraph, match.group("dollar_tex"), display=False, bold=bold)
            elif match.group("bold") is not None:
                self._render_inline(paragraph, match.group("bold_text"), bold=True, italic=italic)
            elif match.group("italic") is not None:
                self._render_inline(paragraph, match.group("italic_text"), bold=bold, italic=True)
            elif match.group("code") is not None:
                run = paragraph.add_run(match.group("code_text"))
                run.font.name = CODE_FONT
                run.font.size = Pt(9.2)
                run.font.color.rgb = CODE
                set_run_east_asian(run, BODY_FONT)
                if bold:
                    run.bold = True
                if italic:
                    run.italic = True
            elif match.group("link") is not None:
                link_text = match.group("link_text")
                link_url = match.group("link_url")
                run = paragraph.add_run(link_text)
                run.font.color.rgb = ACCENT
                run.underline = True
                if bold:
                    run.bold = True
                if italic:
                    run.italic = True
                if link_url and link_url != link_text:
                    tail = paragraph.add_run(f"（{link_url}）")
                    tail.font.size = Pt(9)
                    tail.font.color.rgb = MUTED
            position = match.end()
        if position < len(text):
            run = paragraph.add_run(text[position:])
            run.bold = bold or None
            run.italic = italic or None

    def _add_body_paragraph(self, text: str) -> None:
        if not text.strip():
            return
        self.last_was_numbered = False
        paragraph = self.document.add_paragraph()
        paragraph.paragraph_format.first_line_indent = Pt(21)
        self._render_inline(paragraph, text)

    def _add_heading(self, level: int, text: str) -> None:
        self.last_was_numbered = False
        level = min(max(1, level), 4)
        paragraph = self.document.add_paragraph(style=f"Heading {level}")
        self._render_inline(paragraph, text)
        self.heading_count += 1

    def _add_rule(self) -> None:
        self.last_was_numbered = False
        paragraph = self.document.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(2)
        paragraph.paragraph_format.space_after = Pt(8)
        add_bottom_border(paragraph, color="C9D5E2", size=6, space=2)

    def _add_blockquote(self, lines: list[str]) -> None:
        self.last_was_numbered = False
        paragraph = self.document.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.55)
        paragraph.paragraph_format.right_indent = Cm(0.35)
        paragraph.paragraph_format.space_before = Pt(5)
        paragraph.paragraph_format.space_after = Pt(7)
        paragraph.paragraph_format.line_spacing = 1.3
        add_left_border(paragraph, color="2F6B9A", size=18, space=8)
        shade_paragraph(paragraph, "F2F7FB")
        for index, line in enumerate(lines):
            if index:
                paragraph.add_run().add_break()
            self._render_inline(paragraph, line)

    def _add_code(self, lines: list[str]) -> None:
        self.last_was_numbered = False
        paragraph = self.document.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.3)
        paragraph.paragraph_format.right_indent = Cm(0.2)
        paragraph.paragraph_format.space_before = Pt(5)
        paragraph.paragraph_format.space_after = Pt(7)
        paragraph.paragraph_format.line_spacing = 1.05
        shade_paragraph(paragraph, "F5F7F9")
        add_left_border(paragraph, color="9FB3C8", size=12, space=7)
        for index, line in enumerate(lines):
            if index:
                paragraph.add_run().add_break()
            run = paragraph.add_run(line)
            run.font.name = CODE_FONT
            run.font.size = Pt(8.8)
            run.font.color.rgb = CODE
            set_run_east_asian(run, BODY_FONT)

    def _add_display_math(self, latex: str, bold: bool = False) -> None:
        self.last_was_numbered = False
        paragraph = self.document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_before = Pt(5)
        paragraph.paragraph_format.space_after = Pt(7)
        paragraph.paragraph_format.keep_together = True
        self._append_math(paragraph, latex, display=True, bold=bold)

    def _add_remember_tag(self) -> None:
        self.last_was_numbered = False
        paragraph = self.document.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(8)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.keep_with_next = True
        paragraph.paragraph_format.left_indent = Cm(0.1)
        run = paragraph.add_run("必记")
        run.bold = True
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0xA9, 0x7D, 0x2E)

    def _add_list_item(self, marker: str, text: str, level: int) -> None:
        ordered = marker[0].isdigit()
        if ordered:
            if self.last_was_numbered:
                self.current_list_counter += 1
            else:
                self.current_list_counter = 1
            self.last_was_numbered = True
            prefix = f"{self.current_list_counter}. "
        else:
            self.last_was_numbered = False
            prefix = "• " if level == 0 else "– "
        paragraph = self.document.add_paragraph()
        paragraph.paragraph_format.left_indent = Cm(0.65 + 0.55 * level)
        paragraph.paragraph_format.first_line_indent = Cm(-0.42)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.paragraph_format.line_spacing = 1.3
        run = paragraph.add_run(prefix)
        run.font.color.rgb = ACCENT
        run.bold = ordered
        self._render_inline(paragraph, text)

    def _add_image(self, alt: str, target: str) -> None:
        self.last_was_numbered = False
        target = target.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        title_match = re.match(r'^(?P<path>.+?)\s+"[^"]*"$', target)
        if title_match:
            target = title_match.group("path").strip()
        image_path = Path(target)
        if not image_path.is_absolute():
            image_path = (self.input_path.parent / image_path).resolve()
        if not image_path.is_file():
            self.warnings.append(f"image not found: {target}")
            paragraph = self.document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = paragraph.add_run(f"[图片缺失：{alt or target}]")
            run.font.color.rgb = RED
            return
        try:
            with Image.open(image_path) as image:
                width_px, height_px = image.size
            aspect = height_px / max(1, width_px)
            width_cm = 16.3
            height_cm = width_cm * aspect
            if height_cm > 20.0:
                height_cm = 20.0
                width_cm = height_cm / max(aspect, 0.001)
            paragraph = self.document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.space_before = Pt(8)
            paragraph.paragraph_format.space_after = Pt(2)
            run = paragraph.add_run()
            run.add_picture(str(image_path), width=Cm(width_cm))
            self.image_count += 1
        except Exception as exc:
            self.warnings.append(f"could not insert image {target}: {exc}")
            paragraph = self.document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = paragraph.add_run(f"[图片无法读取：{alt or target}]")
            run.font.color.rgb = RED
            return
        if alt.strip():
            caption = self.document.add_paragraph()
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption.paragraph_format.space_before = Pt(0)
            caption.paragraph_format.space_after = Pt(9)
            caption.paragraph_format.keep_together = True
            run = caption.add_run(alt.strip())
            run.font.size = Pt(9)
            run.font.color.rgb = MUTED

    def _add_table(self, header: list[str], rows: list[list[str]]) -> None:
        if not header:
            return
        self.last_was_numbered = False
        columns = len(header)
        table = self.document.add_table(rows=1 + len(rows), cols=columns)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True
        set_table_borders(table, color="B8C7D6")
        for column_index, text in enumerate(header):
            cell = table.rows[0].cells[column_index]
            shade_cell(cell, "EAF2F8")
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_before = Pt(2)
            paragraph.paragraph_format.space_after = Pt(2)
            self._render_inline(paragraph, text.strip(), bold=True)
            for run in paragraph.runs:
                run.font.size = Pt(9.3)
                if run.bold is None:
                    run.bold = True
        header_row_pr = table.rows[0]._tr.get_or_add_trPr()
        tbl_header = OxmlElement("w:tblHeader")
        tbl_header.set(qn("w:val"), "true")
        header_row_pr.append(tbl_header)
        for row_index, row in enumerate(rows, start=1):
            for column_index in range(columns):
                text = row[column_index] if column_index < len(row) else ""
                cell = table.rows[row_index].cells[column_index]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                paragraph = cell.paragraphs[0]
                paragraph.paragraph_format.space_before = Pt(1)
                paragraph.paragraph_format.space_after = Pt(1)
                paragraph.paragraph_format.line_spacing = 1.16
                self._render_inline(paragraph, text.strip())
                for run in paragraph.runs:
                    if run.font.size is None:
                        run.font.size = Pt(9.2)
        spacer = self.document.add_paragraph()
        spacer.paragraph_format.space_before = Pt(0)
        spacer.paragraph_format.space_after = Pt(2)
        self.table_count += 1

    def _looks_like_block_start(self, line: str) -> bool:
        return bool(
            HEADING_RE.match(line)
            or FENCE_RE.match(line)
            or RULE_RE.match(line)
            or line.lstrip().startswith((">", "$$", "\\["))
            or line.strip() in ("**必记**", "**必背**", "必记", "必背")
            or LIST_RE.match(line)
            or IMAGE_RE.match(line)
        )

    @staticmethod
    def _smart_join(lines: list[str]) -> str:
        result = ""
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if not result:
                result = line
                continue
            if result[-1] in "。！？；：，、）】》”’" or line[0] in "。！？；：，、）】》”’":
                result += line
            elif re.search(r"[\u4e00-\u9fff]", result[-1]) and re.search(r"[\u4e00-\u9fff]", line[0]):
                result += line
            else:
                result += " " + line
        return result

    def _collect_table_row(self, line: str) -> list[str]:
        stripped = line.strip()
        if stripped.startswith("|"):
            stripped = stripped[1:]
        if stripped.endswith("|"):
            stripped = stripped[:-1]
        return [cell.strip() for cell in stripped.split("|")]

    @staticmethod
    def _next_is_display_math(lines: list[str], start: int) -> bool:
        index = start
        while index < len(lines) and not lines[index].strip():
            index += 1
        if index >= len(lines):
            return False
        value = lines[index].strip()
        return value.startswith("$$") or value.startswith("\\[")

    @staticmethod
    def _consume_display_math(
        lines: list[str],
        index: int,
        marker: str,
        closing: str,
    ) -> tuple[str, int]:
        stripped = lines[index].strip()
        if len(stripped) > len(marker) + len(closing) and stripped.endswith(closing):
            return stripped[len(marker):-len(closing)].strip(), index + 1
        equation_lines = [stripped[len(marker):].strip()]
        index += 1
        while index < len(lines):
            current = lines[index]
            if closing in current:
                before, _, after = current.partition(closing)
                if before.strip():
                    equation_lines.append(before.strip())
                if after.strip():
                    equation_lines.append(after.strip())
                index += 1
                break
            equation_lines.append(current)
            index += 1
        return "\n".join(equation_lines).strip(), index

    def build(self) -> None:
        lines = self.body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        index = 0
        while index < len(lines):
            line = lines[index]
            if not line.strip():
                index += 1
                continue
            stripped = line.strip()

            if stripped in ("**必记**", "**必背**", "必记", "必背"):
                self._add_remember_tag()
                self.bold_next_display = self._next_is_display_math(lines, index + 1)
                index += 1
                continue

            fence = FENCE_RE.match(line)
            if fence:
                fence_text = fence.group(1)
                code_lines: list[str] = []
                index += 1
                while index < len(lines):
                    if lines[index].strip().startswith(fence_text[:3]):
                        index += 1
                        break
                    code_lines.append(lines[index])
                    index += 1
                self._add_code(code_lines)
                continue

            if stripped.startswith("$$") or stripped.startswith("\\["):
                marker = "$$" if stripped.startswith("$$") else "\\["
                closing = "$$" if marker == "$$" else "\\]"
                equation, index = self._consume_display_math(lines, index, marker, closing)
                if equation:
                    self._add_display_math(equation, bold=self.bold_next_display)
                self.bold_next_display = False
                continue

            heading = HEADING_RE.match(line)
            if heading:
                self._add_heading(len(heading.group(1)), heading.group(2))
                index += 1
                continue

            if RULE_RE.match(line):
                self._add_rule()
                index += 1
                continue

            image = IMAGE_RE.match(line)
            if image:
                self._add_image(image.group("alt"), image.group("target"))
                index += 1
                continue

            if line.lstrip().startswith(">"):
                quote_lines: list[str] = []
                while index < len(lines) and lines[index].lstrip().startswith(">"):
                    content = lines[index].lstrip()[1:]
                    if content.startswith(" "):
                        content = content[1:]
                    quote_lines.append(content)
                    index += 1
                self._add_blockquote(quote_lines)
                continue

            if "|" in line and index + 1 < len(lines) and TABLE_SEPARATOR_RE.match(lines[index + 1]):
                header = self._collect_table_row(line)
                index += 2
                rows: list[list[str]] = []
                while index < len(lines) and lines[index].strip() and "|" in lines[index]:
                    rows.append(self._collect_table_row(lines[index]))
                    index += 1
                self._add_table(header, rows)
                continue

            list_item = LIST_RE.match(line)
            if list_item:
                level = len(list_item.group(1).replace("\t", "    ")) // 2
                marker = list_item.group(2)
                text_lines = [list_item.group(3)]
                index += 1
                while index < len(lines):
                    continuation = lines[index]
                    if not continuation.strip():
                        break
                    if LIST_RE.match(continuation) or self._looks_like_block_start(continuation):
                        break
                    if continuation.startswith("  ") or continuation.startswith("\t"):
                        text_lines.append(continuation.strip())
                        index += 1
                    else:
                        break
                self._add_list_item(marker, self._smart_join(text_lines), min(level, 3))
                continue

            paragraph_lines = [line]
            index += 1
            while index < len(lines):
                if not lines[index].strip():
                    break
                if self._looks_like_block_start(lines[index]):
                    break
                if "|" in lines[index] and index + 1 < len(lines) and TABLE_SEPARATOR_RE.match(lines[index + 1]):
                    break
                paragraph_lines.append(lines[index])
                index += 1
            self._add_body_paragraph(self._smart_join(paragraph_lines))

        self.document.save(self.output_path)


def main() -> int:
    args = parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    input_path = Path(args.input).resolve()
    output_path = Path(args.output).resolve()
    if input_path.suffix.lower() not in (".md", ".markdown", ".txt"):
        raise ValueError("input must be a .md, .markdown, or .txt file")
    if output_path.suffix.lower() != ".docx":
        raise ValueError("output must end in .docx")
    if not input_path.is_file():
        raise ValueError(f"input file not found: {input_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    builder = NotesBuilder(input_path, output_path, args.title, args.subtitle)
    builder.build()
    payload = {
        "path": str(output_path),
        "bytes": output_path.stat().st_size,
        "title": builder.title,
        "headings": builder.heading_count,
        "equations": builder.equation_count,
        "tables": builder.table_count,
        "images": builder.image_count,
        "warnings": builder.warnings,
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"textbook_docx: {exc}", file=sys.stderr)
        raise SystemExit(1)
