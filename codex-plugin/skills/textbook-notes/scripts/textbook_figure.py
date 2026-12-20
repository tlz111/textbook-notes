#!/usr/bin/env python3
"""Draw explanatory diagrams for textbook study notes with Pillow."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import deque
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFont


INK = "#17324D"
MUTED = "#556579"
GRID = "#D8E0E8"
AXIS = "#34495E"
ACCENT = "#2F6B9A"
BORDER = "#9FB3C8"
WHITE = "#FFFFFF"
RED = "#C0504D"
TONES = {
    "blue": ("#E8F1F8", "#2F6B9A", "#17324D"),
    "green": ("#EAF5EF", "#3A7D5D", "#173B2B"),
    "amber": ("#FBF3E2", "#A97D2E", "#4A3714"),
    "rose": ("#FBEDEC", "#A95751", "#4A2421"),
    "neutral": ("#F1F4F7", "#6B7C8F", "#25323F"),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", required=True, choices=["s_plane", "flow", "axes", "primitives"])
    parser.add_argument("--spec", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args()


def hex_rgba(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        raise ValueError(f"invalid color: {value}")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), alpha)


def font_candidates(bold: bool) -> list[str]:
    if sys.platform.startswith("win"):
        return [
            "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/simsun.ttc",
            "C:/Windows/Fonts/Deng.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]
    if sys.platform == "darwin":
        return [
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
        ]
    return [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
        if bold
        else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]


class Figure:
    def __init__(self, width: int, height: int, title: str = "") -> None:
        self.width = max(320, min(4200, int(width)))
        self.height = max(220, min(4200, int(height)))
        self.image = Image.new("RGBA", (self.width, self.height), WHITE)
        self.draw = ImageDraw.Draw(self.image)
        self.title = title
        self.warnings: list[str] = []
        self._font_paths: dict[bool, str | None] = {}
        self._fonts: dict[tuple[int, bool], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
        for bold in (False, True):
            path = next((p for p in font_candidates(bold) if os.path.exists(p)), None)
            self._font_paths[bold] = path
        if self._font_paths[False] is None:
            self.warnings.append(
                "No CJK-capable font was found; labels may render as boxes or fall back to a non-CJK font."
            )

    def font(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        key = (int(size), bold)
        if key in self._fonts:
            return self._fonts[key]
        path = self._font_paths[bold] or self._font_paths[False]
        if path is not None:
            try:
                font = ImageFont.truetype(path, int(size))
            except Exception:
                font = ImageFont.load_default()
        else:
            font = ImageFont.load_default()
        self._fonts[key] = font
        return font

    def text_width(self, text: str, size: int, bold: bool = False) -> int:
        box = self.draw.textbbox((0, 0), text or " ", font=self.font(size, bold))
        return int(box[2] - box[0])

    def wrap(self, text: str, size: int, max_width: int, bold: bool = False) -> list[str]:
        if max_width <= 1:
            return [text]
        lines: list[str] = []
        for paragraph in str(text).split("\n"):
            if not paragraph:
                lines.append("")
                continue
            current = ""
            for char in paragraph:
                if char == " " and current:
                    candidate = current + char
                    if self.text_width(candidate, size, bold) <= max_width:
                        current = candidate
                        continue
                candidate = current + char
                if self.text_width(candidate, size, bold) <= max_width or not current:
                    current = candidate
                else:
                    lines.append(current.rstrip())
                    current = char.lstrip()
            if current:
                lines.append(current.rstrip())
        return lines or [""]

    def multiline(
        self,
        x: float,
        y: float,
        text: str,
        size: int,
        color: str,
        max_width: int | None = None,
        align: str = "center",
        bold: bool = False,
        line_gap: int = 6,
    ) -> int:
        lines = self.wrap(text, size, max_width, bold) if max_width else str(text).split("\n")
        font = self.font(size, bold)
        line_height = size + line_gap
        for index, line in enumerate(lines):
            line_y = y + index * line_height
            if align == "left":
                self.draw.text((x, line_y), line, font=font, fill=color)
            elif align == "right":
                self.draw.text((x, line_y), line, font=font, fill=color, anchor="ra")
            else:
                self.draw.text((x, line_y), line, font=font, fill=color, anchor="ma")
        return len(lines) * line_height

    def arrow(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: str = MUTED,
        width: int = 3,
        head: int = 13,
    ) -> None:
        x1, y1 = start
        x2, y2 = end
        if abs(x2 - x1) + abs(y2 - y1) < 1:
            return
        angle = math.atan2(y2 - y1, x2 - x1)
        shaft_end = (x2 - head * 0.75 * math.cos(angle), y2 - head * 0.75 * math.sin(angle))
        self.draw.line([start, shaft_end], fill=color, width=width)
        left = (
            x2 - head * math.cos(angle - math.pi / 7),
            y2 - head * math.sin(angle - math.pi / 7),
        )
        right = (
            x2 - head * math.cos(angle + math.pi / 7),
            y2 - head * math.sin(angle + math.pi / 7),
        )
        self.draw.polygon([end, left, right], fill=color)

    def dashed(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: str = MUTED,
        width: int = 2,
        dash: int = 12,
        gap: int = 8,
    ) -> None:
        x1, y1 = start
        x2, y2 = end
        length = math.hypot(x2 - x1, y2 - y1)
        if length == 0:
            return
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        position = 0.0
        while position < length:
            segment = min(dash, length - position)
            self.draw.line(
                [
                    (x1 + ux * position, y1 + uy * position),
                    (x1 + ux * (position + segment), y1 + uy * (position + segment)),
                ],
                fill=color,
                width=width,
            )
            position += dash + gap

    def title_text(self, text: str, size: int = 38) -> None:
        if not text:
            return
        self.multiline(self.width / 2, 18, text, size, INK, max_width=self.width - 120, bold=True)

    def roc_panel(
        self,
        rect: tuple[int, int, int, int],
        panel: dict[str, Any],
        index: int,
    ) -> None:
        if not isinstance(panel, dict):
            raise ValueError("each s_plane panel must be a JSON object")
        for key in ("poles", "zeros", "rocs", "annotations"):
            if key in panel and not isinstance(panel[key], list):
                raise ValueError(f"s_plane panel '{key}' must be an array")
        for pole in panel.get("poles", []):
            if not isinstance(pole, dict) or "re" not in pole:
                raise ValueError(
                    "poles must be objects like {\"re\": -1, \"im\": 0, \"label\": \"-a\"}"
                )
        for zero in panel.get("zeros", []):
            if not isinstance(zero, dict) or "re" not in zero:
                raise ValueError(
                    "zeros must be objects like {\"re\": -1, \"im\": 0, \"label\": \"-a\"}"
                )
        for region in panel.get("rocs", []):
            if not isinstance(region, dict) or "kind" not in region:
                raise ValueError(
                    "rocs must be objects like {\"kind\": \"halfplane\", \"boundary\": -1, "
                    "\"side\": \"right\", \"label\": \"σ > -a\"}"
                )
        for note in panel.get("annotations", []):
            if not isinstance(note, dict) or "x" not in note or "y" not in note:
                raise ValueError("annotations must be objects with 'x', 'y', and 'text'")
        left, top, right, bottom = rect
        xlim = panel.get("xlim", [-2, 2])
        ylim = panel.get("ylim", [-2, 2])
        xmin, xmax = float(xlim[0]), float(xlim[1])
        ymin, ymax = float(ylim[0]), float(ylim[1])
        if xmax <= xmin or ymax <= ymin:
            raise ValueError("s_plane panel needs increasing xlim and ylim")

        side = min(right - left, bottom - top)
        plot_left = left + (right - left - side) / 2
        plot_right = plot_left + side
        plot_top = top + (bottom - top - side) / 2
        plot_bottom = plot_top + side

        def px(value: float) -> float:
            return plot_left + (value - xmin) / (xmax - xmin) * (plot_right - plot_left)

        def py(value: float) -> float:
            return plot_bottom - (value - ymin) / (ymax - ymin) * (plot_bottom - plot_top)

        panel_title = panel.get("title", "")
        if panel_title:
            self.multiline(
                (left + right) / 2,
                max(4, top - 36),
                panel_title,
                24,
                INK,
                max_width=max(40, right - left),
                bold=True,
            )
        self.draw.rectangle([plot_left, plot_top, plot_right, plot_bottom], fill="#FCFDFE", outline=BORDER, width=2)

        # Shaded convergence regions.
        overlay = Image.new("RGBA", self.image.size, (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        for region in panel.get("rocs", []):
            kind = region.get("kind", "halfplane")
            color = region.get("color", ACCENT)
            alpha = int(255 * float(region.get("alpha", 0.15)))
            if kind == "halfplane":
                boundary = float(region.get("boundary", 0))
                fill_x = xmin if region.get("side", "right") == "right" else xmax
                if region.get("side", "right") == "right":
                    x1, x2 = max(xmin, boundary), xmax
                else:
                    x1, x2 = xmin, min(xmax, boundary)
                if x2 <= x1:
                    continue
                odraw.rectangle([px(x1), plot_top, px(x2), plot_bottom], fill=hex_rgba(color, alpha))
            elif kind == "strip":
                x1 = max(xmin, float(region.get("from", xmin)))
                x2 = min(xmax, float(region.get("to", xmax)))
                if x2 <= x1:
                    continue
                odraw.rectangle([px(x1), plot_top, px(x2), plot_bottom], fill=hex_rgba(color, alpha))
            elif kind == "circle":
                cx, cy, radius = float(region["cx"]), float(region["cy"]), float(region["radius"])
                odraw.ellipse(
                    [px(cx - radius), py(cy + radius), px(cx + radius), py(cy - radius)],
                    fill=hex_rgba(color, alpha),
                )
        self.image.alpha_composite(overlay)
        self.draw = ImageDraw.Draw(self.image)

        # Grid and ticks.
        x_ticks = panel.get("xticks")
        y_ticks = panel.get("yticks")
        if x_ticks is None:
            x_ticks = auto_ticks(xmin, xmax)
        if y_ticks is None:
            y_ticks = auto_ticks(ymin, ymax)
        for value in x_ticks:
            if not (xmin < value < xmax):
                continue
            x = px(value)
            self.draw.line([(x, plot_top), (x, plot_bottom)], fill=GRID, width=1)
        for value in y_ticks:
            if not (ymin < value < ymax):
                continue
            y = py(value)
            self.draw.line([(plot_left, y), (plot_right, y)], fill=GRID, width=1)

        # Axes through the origin when it is visible.
        x_axis_y = py(0) if ymin <= 0 <= ymax else (plot_bottom if ymin > 0 else plot_top)
        y_axis_x = px(0) if xmin <= 0 <= xmax else (plot_left if xmin > 0 else plot_right)
        self.draw.line([(plot_left, x_axis_y), (plot_right, x_axis_y)], fill=AXIS, width=2)
        self.draw.line([(y_axis_x, plot_top), (y_axis_x, plot_bottom)], fill=AXIS, width=2)
        self.arrow((plot_right - 24, x_axis_y), (plot_right, x_axis_y), AXIS, width=2, head=10)
        self.arrow((y_axis_x, plot_top + 24), (y_axis_x, plot_top), AXIS, width=2, head=10)
        self.draw.text((plot_right - 16, x_axis_y - 20), panel.get("xlabel", "σ"), font=self.font(20), fill=AXIS, anchor="ra")
        self.draw.text((y_axis_x + 12, plot_top + 16), panel.get("ylabel", "jω"), font=self.font(20), fill=AXIS, anchor="lm")

        # Tick values, omitting zero because the axes cross there.
        for value in x_ticks:
            if not (xmin <= value <= xmax) or abs(value) < 1e-9:
                continue
            x = px(value)
            self.draw.line([(x, x_axis_y - 5), (x, x_axis_y + 5)], fill=AXIS, width=2)
            self.draw.text((x, x_axis_y + 9), format_tick(value), font=self.font(17), fill=MUTED, anchor="ma")
        for value in y_ticks:
            if not (ymin <= value <= ymax) or abs(value) < 1e-9:
                continue
            y = py(value)
            self.draw.line([(y_axis_x - 5, y), (y_axis_x + 5, y)], fill=AXIS, width=2)
            self.draw.text((y_axis_x - 9, y), format_tick(value), font=self.font(17), fill=MUTED, anchor="rm")

        # ROC boundaries and labels.
        for region in panel.get("rocs", []):
            kind = region.get("kind", "halfplane")
            color = region.get("color", RED)
            if kind == "halfplane":
                boundary = float(region.get("boundary", 0))
                if xmin <= boundary <= xmax:
                    self.dashed((px(boundary), plot_top), (px(boundary), plot_bottom), color, width=2)
                label = region.get("label")
                if label:
                    position = region.get("label_pos")
                    if position:
                        label_x, label_y = float(position[0]), float(position[1])
                    elif region.get("side", "right") == "right":
                        label_x = (boundary + xmax) / 2
                        label_y = ymin + 0.72 * (ymax - ymin)
                    else:
                        label_x = (xmin + boundary) / 2
                        label_y = ymin + 0.72 * (ymax - ymin)
                    self.draw.text((px(label_x), py(label_y)), label, font=self.font(22, True), fill=color, anchor="mm")
            elif kind == "strip":
                label = region.get("label")
                if label:
                    x1, x2 = float(region.get("from", xmin)), float(region.get("to", xmax))
                    self.draw.text(
                        (px((x1 + x2) / 2), py(ymin + 0.72 * (ymax - ymin))),
                        label,
                        font=self.font(22, True),
                        fill=color,
                        anchor="mm",
                    )

        # Poles and zeros.
        for pole in panel.get("poles", []):
            x, y = float(pole["re"]), float(pole.get("im", 0))
            if not (xmin <= x <= xmax and ymin <= y <= ymax):
                continue
            cx, cy = px(x), py(y)
            size = 9
            self.draw.line([(cx - size, cy - size), (cx + size, cy + size)], fill=RED, width=3)
            self.draw.line([(cx - size, cy + size), (cx + size, cy - size)], fill=RED, width=3)
            label = pole.get("label")
            if label:
                self.draw.text((cx + 13, cy - 13), label, font=self.font(19, True), fill=RED)
        for zero in panel.get("zeros", []):
            x, y = float(zero["re"]), float(zero.get("im", 0))
            if not (xmin <= x <= xmax and ymin <= y <= ymax):
                continue
            cx, cy = px(x), py(y)
            self.draw.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], outline=ACCENT, width=3)
            label = zero.get("label")
            if label:
                self.draw.text((cx + 13, cy - 13), label, font=self.font(19, True), fill=ACCENT)

        for note in panel.get("annotations", []):
            x, y = float(note["x"]), float(note["y"])
            self.draw.text(
                (px(x), py(y)),
                str(note.get("text", "")),
                font=self.font(int(note.get("size", 16)), bool(note.get("bold", False))),
                fill=note.get("color", MUTED),
                anchor=note.get("anchor", "mm"),
            )

    def flow(self, spec: dict[str, Any]) -> None:
        nodes = list(spec.get("nodes", []))
        edges = list(spec.get("edges", []))
        if not isinstance(spec.get("nodes"), list) or not nodes:
            raise ValueError("flow needs a non-empty nodes array")
        if any(not isinstance(node, dict) or "id" not in node or "label" not in node for node in nodes):
            raise ValueError("each flow node must be an object with 'id' and 'label'")
        if not isinstance(spec.get("edges", []), list):
            raise ValueError("flow edges must be an array")
        if any(not isinstance(edge, dict) or "from" not in edge or "to" not in edge for edge in edges):
            raise ValueError("each flow edge must be an object with 'from' and 'to'")
        by_id = {str(node["id"]): node for node in nodes}
        if len(by_id) != len(nodes):
            raise ValueError("flow node ids must be unique")
        for edge in edges:
            if str(edge.get("from")) not in by_id or str(edge.get("to")) not in by_id:
                raise ValueError(f"flow edge refers to an unknown node: {edge}")
        direction = spec.get("direction", "horizontal")
        positions = spec.get("positions")
        if positions is not None:
            for node in nodes:
                point = positions.get(str(node["id"]))
                if not isinstance(point, (list, tuple)) or len(point) != 2:
                    raise ValueError(f"flow positions must give [x, y] for every node; missing {node['id']}")
                node["_pos"] = (float(point[0]), float(point[1]))
        else:
            incoming = {str(node["id"]): [] for node in nodes}
            outgoing: dict[str, list[str]] = {str(node["id"]): [] for node in nodes}
            for edge in edges:
                source, target = str(edge["from"]), str(edge["to"])
                outgoing[source].append(target)
                incoming[target].append(source)
            indegree = {node_id: len(values) for node_id, values in incoming.items()}
            queue = deque(sorted(node_id for node_id, value in indegree.items() if value == 0))
            levels = {node_id: 0 for node_id in by_id}
            while queue:
                source = queue.popleft()
                for target in outgoing[source]:
                    levels[target] = max(levels[target], levels[source] + 1)
                    indegree[target] -= 1
                    if indegree[target] == 0:
                        queue.append(target)
            unassigned = [node_id for node_id, value in indegree.items() if value > 0]
            for node_id in unassigned:
                levels[node_id] = max(levels.values(), default=0) + 1
            groups: dict[int, list[str]] = {}
            for node in nodes:
                node_id = str(node["id"])
                groups.setdefault(levels[node_id], []).append(node_id)
            level_count = max(groups, default=0) + 1
            max_group = max(len(group) for group in groups.values())
            margin_x, margin_top, margin_bottom = 60, 80 if self.title else 40, 50
            gap = 64
            if direction == "horizontal":
                node_w = min(300, max(130, (self.width - margin_x * 2 - gap * (level_count - 1)) / max(1, level_count)))
                node_h = min(86, max(52, (self.height - margin_top - margin_bottom - 30 * (max_group - 1)) / max(1, max_group)))
                total_width = level_count * node_w + max(0, level_count - 1) * gap
                start_center_x = (self.width - total_width) / 2 + node_w / 2
                for level, group in groups.items():
                    center_x = start_center_x + level * (node_w + gap)
                    group_height = len(group) * node_h + max(0, len(group) - 1) * 30
                    start_y = margin_top + (self.height - margin_top - margin_bottom - group_height) / 2
                    for position_in_group, node_id in enumerate(group):
                        by_id[node_id]["_center"] = (center_x, start_y + position_in_group * (node_h + 30) + node_h / 2)
                        by_id[node_id]["_size"] = (node_w, node_h)
            else:
                node_w = min(360, max(180, (self.width - margin_x * 2 - 30 * (max_group - 1)) / max(1, max_group)))
                node_h = min(84, max(52, (self.height - margin_top - margin_bottom - gap * (level_count - 1)) / max(1, level_count)))
                total_height = level_count * node_h + max(0, level_count - 1) * gap
                start_center_y = margin_top + (self.height - margin_top - margin_bottom - total_height) / 2 + node_h / 2
                for level, group in groups.items():
                    center_y = start_center_y + level * (node_h + gap)
                    group_width = len(group) * node_w + max(0, len(group) - 1) * 30
                    start_x = margin_x + (self.width - margin_x * 2 - group_width) / 2
                    for position_in_group, node_id in enumerate(group):
                        by_id[node_id]["_center"] = (start_x + position_in_group * (node_w + 30) + node_w / 2, center_y)
                        by_id[node_id]["_size"] = (node_w, node_h)

        if positions is not None:
            for node in nodes:
                node_w = float(spec.get("node_width", 290))
                node_h = float(spec.get("node_height", 78))
                node["_center"] = (node["_pos"][0] * self.width, node["_pos"][1] * self.height)
                node["_size"] = (node_w, node_h)

        node_font = int(spec.get("font_size", 21))
        for node in nodes:
            cx, cy = node["_center"]
            w, h = node["_size"]
            tone = TONES.get(str(node.get("tone", "blue")), TONES["blue"])
            fill, stroke, text_color = tone
            self.draw.rounded_rectangle(
                [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2],
                radius=14,
                fill=fill,
                outline=stroke,
                width=2,
            )
            lines = self.wrap(str(node.get("label", "")), node_font, int(w - 24), True)
            line_height = node_font + 8
            start_y = cy - (len(lines) * line_height) / 2
            for line_index, line in enumerate(lines):
                self.draw.text(
                    (cx, start_y + line_index * line_height),
                    line,
                    font=self.font(node_font, True),
                    fill=text_color,
                    anchor="ma",
                )
            description = node.get("description")
            if description:
                self.draw.text(
                    (cx, cy + h / 2 + 7),
                    str(description),
                    font=self.font(14),
                    fill=MUTED,
                    anchor="ma",
                )

        def edge_point(node: dict[str, Any], toward: tuple[float, float]) -> tuple[float, float]:
            cx, cy = node["_center"]
            w, h = node["_size"]
            dx, dy = toward[0] - cx, toward[1] - cy
            if abs(dx) + abs(dy) < 1:
                return (cx, cy)
            scale = min(
                (w / 2) / abs(dx) if abs(dx) > 1e-9 else float("inf"),
                (h / 2) / abs(dy) if abs(dy) > 1e-9 else float("inf"),
            )
            return (cx + dx * scale, cy + dy * scale)

        for edge in edges:
            source = by_id[str(edge["from"])]
            target = by_id[str(edge["to"])]
            start = edge_point(source, target["_center"])
            end = edge_point(target, source["_center"])
            color = edge.get("color", "#718096")
            self.arrow(start, end, color, width=int(edge.get("width", 2)), head=int(edge.get("head", 11)))
            label = edge.get("label")
            if label:
                mid = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
                font = self.font(15, True)
                bbox = self.draw.textbbox(mid, str(label), font=font, anchor="mm")
                self.draw.rounded_rectangle(
                    [bbox[0] - 5, bbox[1] - 3, bbox[2] + 5, bbox[3] + 3],
                    radius=4,
                    fill=WHITE,
                )
                self.draw.text(mid, str(label), font=font, fill=MUTED, anchor="mm")

    def axes_plot(self, spec: dict[str, Any]) -> None:
        if not isinstance(spec.get("series", []), list):
            raise ValueError("axes series must be an array")
        for series in spec.get("series", []):
            if not isinstance(series, dict) or not isinstance(series.get("points", []), list):
                raise ValueError("each axes series must be an object with a 'points' array")
            for point in series.get("points", []):
                if not isinstance(point, (list, tuple)) or len(point) != 2:
                    raise ValueError("each axes series point must be [x, y]")
        xlim = spec.get("xlim", [-1, 5])
        ylim = spec.get("ylim", [-1, 2])
        xmin, xmax = float(xlim[0]), float(xlim[1])
        ymin, ymax = float(ylim[0]), float(ylim[1])
        if xmax <= xmin or ymax <= ymin:
            raise ValueError("axes needs increasing xlim and ylim")
        left, top = 74, 84 if self.title else 50
        right, bottom = self.width - 54, self.height - 68

        def px(value: float) -> float:
            return left + (value - xmin) / (xmax - xmin) * (right - left)

        def py(value: float) -> float:
            return bottom - (value - ymin) / (ymax - ymin) * (bottom - top)

        if spec.get("y_grid", True):
            for value in spec.get("yticks", auto_ticks(ymin, ymax)):
                if ymin <= value <= ymax:
                    self.draw.line([(left, py(value)), (right, py(value))], fill=GRID, width=1)
        if spec.get("x_grid", True):
            for value in spec.get("xticks", auto_ticks(xmin, xmax)):
                if xmin <= value <= xmax:
                    self.draw.line([(px(value), top), (px(value), bottom)], fill=GRID, width=1)

        x_axis_y = py(0) if ymin <= 0 <= ymax else (bottom if ymin > 0 else top)
        y_axis_x = px(0) if xmin <= 0 <= xmax else (left if xmin > 0 else right)
        self.draw.line([(left, x_axis_y), (right, x_axis_y)], fill=AXIS, width=2)
        self.draw.line([(y_axis_x, top), (y_axis_x, bottom)], fill=AXIS, width=2)
        self.arrow((right - 28, x_axis_y), (right, x_axis_y), AXIS, width=2, head=10)
        self.arrow((y_axis_x, top + 28), (y_axis_x, top), AXIS, width=2, head=10)
        self.draw.text((left + 12, top + 16), spec.get("ylabel", ""), font=self.font(20), fill=AXIS, anchor="lm")
        ticks = spec.get("xticks", auto_ticks(xmin, xmax))
        for value in ticks:
            if not (xmin <= value <= xmax):
                continue
            self.draw.line([(px(value), x_axis_y - 5), (px(value), x_axis_y + 5)], fill=AXIS, width=2)
            self.draw.text((px(value), x_axis_y + 10), format_tick(value), font=self.font(16), fill=MUTED, anchor="ma")
        for value in spec.get("yticks", auto_ticks(ymin, ymax)):
            if abs(value) < 1e-9:
                continue
            if not (ymin <= value <= ymax):
                continue
            self.draw.line([(y_axis_x - 5, py(value)), (y_axis_x + 5, py(value))], fill=AXIS, width=2)
            self.draw.text((y_axis_x - 9, py(value)), format_tick(value), font=self.font(16), fill=MUTED, anchor="rm")

        overlay = Image.new("RGBA", self.image.size, (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        for region in spec.get("shaded", []):
            x1, x2 = float(region.get("x1", xmin)), float(region.get("x2", xmax))
            odraw.rectangle(
                [px(max(xmin, x1)), top, px(min(xmax, x2)), bottom],
                fill=hex_rgba(region.get("color", ACCENT), int(255 * float(region.get("alpha", 0.12)))),
            )
        self.image.alpha_composite(overlay)
        self.draw = ImageDraw.Draw(self.image)

        for series in spec.get("series", []):
            points = [(float(p[0]), float(p[1])) for p in series.get("points", [])]
            if not points:
                continue
            color = series.get("color", ACCENT)
            style = series.get("style", "line")
            width = int(series.get("width", 3))
            if style == "stem":
                for x, y in points:
                    self.draw.line([(px(x), py(0) if ymin <= 0 <= ymax else bottom), (px(x), py(y))], fill=color, width=width)
                    self.draw.ellipse([px(x) - 5, py(y) - 5, px(x) + 5, py(y) + 5], fill=color)
            elif style == "scatter":
                for x, y in points:
                    self.draw.ellipse([px(x) - 5, py(y) - 5, px(x) + 5, py(y) + 5], fill=color)
            elif series.get("dash"):
                for first, second in zip(points, points[1:]):
                    self.dashed((px(first[0]), py(first[1])), (px(second[0]), py(second[1])), color, width=width)
            else:
                self.draw.line([(px(x), py(y)) for x, y in points], fill=color, width=width, joint="curve")

        for marker in spec.get("markers", []):
            x, y = float(marker["x"]), float(marker["y"])
            if not (xmin <= x <= xmax and ymin <= y <= ymax):
                continue
            self.draw.ellipse([px(x) - 6, py(y) - 6, px(x) + 6, py(y) + 6], fill=marker.get("color", RED))
            label = marker.get("label")
            if label:
                self.draw.text((px(x) + 9, py(y) - 10), str(label), font=self.font(14, True), fill=marker.get("color", RED))
        for note in spec.get("annotations", []):
            self.draw.text(
                (px(float(note["x"])), py(float(note["y"]))),
                str(note.get("text", "")),
                font=self.font(int(note.get("size", 15)), bool(note.get("bold", False))),
                fill=note.get("color", MUTED),
                anchor=note.get("anchor", "mm"),
            )

        self.draw.text(
            (right, bottom + 34),
            spec.get("xlabel", "t"),
            font=self.font(18),
            fill=AXIS,
            anchor="ra",
        )

        series = spec.get("series", [])
        if spec.get("legend", True) and len(series) > 1:
            entries = [(str(item.get("name", "")), item.get("color", ACCENT)) for item in series]
            entries = [(name, color) for name, color in entries if name]
            if entries:
                width = max(self.text_width(name, 15, True) for name, _ in entries) + 52
                height = len(entries) * 25 + 18
                lx, ly = right - width - 14, top + 12
                self.draw.rounded_rectangle([lx, ly, lx + width, ly + height], radius=6, fill=WHITE, outline=BORDER, width=1)
                for index, (name, color) in enumerate(entries):
                    yy = ly + 12 + index * 25
                    self.draw.line([(lx + 12, yy + 8), (lx + 38, yy + 8)], fill=color, width=3)
                    self.draw.text((lx + 46, yy + 2), name, font=self.font(15, True), fill=INK)

    def primitives(self, spec: dict[str, Any]) -> None:
        elements = spec.get("elements")
        if not isinstance(elements, list):
            raise ValueError("primitives needs an elements array")
        w, h = self.width, self.height

        def xy(value: Any) -> tuple[float, float]:
            if isinstance(value, dict):
                return (float(value.get("x", 0)) * w / 1000, float(value.get("y", 0)) * h / 1000)
            return (float(value[0]) * w / 1000, float(value[1]) * h / 1000)

        for element in elements:
            kind = element.get("type")
            if kind == "line":
                points = [xy(point) for point in element.get("points", [])]
                if len(points) >= 2:
                    self.draw.line(points, fill=element.get("color", INK), width=int(element.get("width", 2)), joint="curve")
            elif kind == "dashed":
                points = [xy(point) for point in element.get("points", [])]
                for first, second in zip(points, points[1:]):
                    self.dashed(first, second, element.get("color", MUTED), int(element.get("width", 2)))
            elif kind == "arrow":
                start = xy(element["from"])
                end = xy(element["to"])
                self.arrow(start, end, element.get("color", MUTED), int(element.get("width", 2)), int(element.get("head", 12)))
            elif kind in ("rect", "box"):
                x1, y1 = xy((element.get("x", 0), element.get("y", 0)))
                x2, y2 = xy((float(element.get("x", 0)) + float(element.get("w", 0)), float(element.get("y", 0)) + float(element.get("h", 0))))
                radius = int(element.get("radius", 0))
                if radius > 0:
                    self.draw.rounded_rectangle(
                        [x1, y1, x2, y2],
                        radius=radius,
                        fill=element.get("fill"),
                        outline=element.get("stroke", BORDER),
                        width=int(element.get("stroke_width", 2)),
                    )
                else:
                    self.draw.rectangle(
                        [x1, y1, x2, y2],
                        fill=element.get("fill"),
                        outline=element.get("stroke", BORDER),
                        width=int(element.get("stroke_width", 2)),
                    )
                if element.get("text"):
                    self.draw.text(
                        ((x1 + x2) / 2, (y1 + y2) / 2),
                        str(element["text"]),
                        font=self.font(int(element.get("font_size", 20)), bool(element.get("bold", True))),
                        fill=element.get("text_color", INK),
                        anchor="mm",
                    )
            elif kind == "ellipse":
                x1, y1 = xy((element.get("x", 0), element.get("y", 0)))
                x2, y2 = xy((float(element.get("x", 0)) + float(element.get("w", 0)), float(element.get("y", 0)) + float(element.get("h", 0))))
                self.draw.ellipse(
                    [x1, y1, x2, y2],
                    fill=element.get("fill"),
                    outline=element.get("stroke", BORDER),
                    width=int(element.get("stroke_width", 2)),
                )
                if element.get("text"):
                    self.draw.text(
                        ((x1 + x2) / 2, (y1 + y2) / 2),
                        str(element["text"]),
                        font=self.font(int(element.get("font_size", 20)), bool(element.get("bold", True))),
                        fill=element.get("text_color", INK),
                        anchor="mm",
                    )
            elif kind == "text":
                x, y = xy((element.get("x", 0), element.get("y", 0)))
                self.draw.text(
                    (x, y),
                    str(element.get("text", "")),
                    font=self.font(int(element.get("font_size", 20)), bool(element.get("bold", False))),
                    fill=element.get("color", INK),
                    anchor=element.get("anchor", "mm"),
                )
            else:
                raise ValueError(f"unknown primitives element: {kind}")


def auto_ticks(low: float, high: float) -> list[float]:
    span = high - low
    if span <= 0:
        return [low]
    raw_step = span / 6
    power = 10 ** math.floor(math.log10(raw_step))
    candidate = raw_step / power
    if candidate <= 1:
        step = power
    elif candidate <= 2:
        step = 2 * power
    elif candidate <= 5:
        step = 5 * power
    else:
        step = 10 * power
    first = math.ceil(low / step) * step
    count = int(math.floor((high - first) / step)) + 1
    return [round(first + i * step, 10) for i in range(max(0, count))]


def format_tick(value: float) -> str:
    if abs(value) < 1e-9:
        return "0"
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text.replace("-", "−")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args()
    with open(args.spec, "r", encoding="utf-8-sig") as handle:
        spec = json.load(handle)
    if not isinstance(spec, dict):
        raise ValueError("figure spec must be a JSON object")
    figure = Figure(int(spec.get("width", 1500)), int(spec.get("height", 760)), str(spec.get("title", "")))
    figure.title_text(figure.title)
    if args.kind == "s_plane":
        panels = spec.get("panels")
        if not panels:
            panels = [spec]
        if not isinstance(panels, list):
            raise ValueError("s_plane 'panels' must be an array")
        if len(panels) > 4:
            raise ValueError("s_plane supports at most four panels")
        left, right = 54, 42
        top = 126 if figure.title else 56
        bottom = figure.height - 42
        gap = 32
        panel_width = (figure.width - left - right - gap * (len(panels) - 1)) / len(panels)
        for index, panel in enumerate(panels):
            panel_left = left + index * (panel_width + gap)
            figure.roc_panel(
                (int(panel_left), int(top), int(panel_left + panel_width), int(bottom)),
                panel,
                index,
            )
    elif args.kind == "flow":
        figure.flow(spec)
    elif args.kind == "axes":
        figure.axes_plot(spec)
    elif args.kind == "primitives":
        figure.primitives(spec)
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    figure.image.convert("RGB").save(args.output, format="PNG", optimize=True)
    payload = {
        "path": os.path.abspath(args.output),
        "width": figure.width,
        "height": figure.height,
        "kind": args.kind,
        "warnings": figure.warnings,
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"textbook_figure: {exc}", file=sys.stderr)
        raise SystemExit(1)
