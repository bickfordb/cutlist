#!/usr/bin/env python3
"""Cut list optimizer for plywood sheet goods.

Minimizes the number of full sheets needed using guillotine bin packing,
then suggests a cut sequence that minimizes the number of long cuts.
"""

import argparse
import csv
import math
import sys
from dataclasses import dataclass, field


@dataclass
class Part:
    name: str
    width: float
    height: float
    qty: int
    thickness: float = 0

    def area(self):
        return self.width * self.height


@dataclass
class Placement:
    name: str
    x: float
    y: float
    width: float
    height: float
    rotated: bool
    final_width: float = 0.0
    final_height: float = 0.0

    def area(self):
        return self.width * self.height


@dataclass
class FreeRect:
    x: float
    y: float
    width: float
    height: float

    def area(self):
        return self.width * self.height


@dataclass
class Sheet:
    width: float
    height: float
    kerf: float
    placements: list = field(default_factory=list)
    free_rects: list = field(default_factory=list)

    def __post_init__(self):
        self.free_rects = [FreeRect(0, 0, self.width, self.height)]

    def used_area(self):
        return sum(p.area() for p in self.placements)

    def waste_pct(self):
        total = self.width * self.height
        return (1 - self.used_area() / total) * 100

    def try_place(self, pw, ph):
        """Find the best free rect for a part of size pw x ph.

        Returns (rect_index, rotated, score) or None if it doesn't fit.
        Best = smallest area remainder (Best Area Fit).
        """
        best = None
        for i, r in enumerate(self.free_rects):
            for rotated, (w, h) in enumerate([(pw, ph), (ph, pw)]):
                if w <= r.width + 1e-9 and h <= r.height + 1e-9:
                    score = r.area() - w * h
                    if best is None or score < best[2]:
                        best = (i, bool(rotated), score)
        return best

    def place(self, name, pw, ph, rect_idx, rotated, final_w=0.0, final_h=0.0):
        """Place a part into the given free rect and guillotine-split the remainder."""
        r = self.free_rects.pop(rect_idx)
        w, h = (ph, pw) if rotated else (pw, ph)
        fw, fh = (final_h, final_w) if rotated else (final_w, final_h)

        self.placements.append(Placement(name, r.x, r.y, w, h, rotated, fw or w, fh or h))

        # Remaining space after placing the part (with kerf)
        right_w = r.width - w - self.kerf
        bottom_h = r.height - h - self.kerf

        # Choose split direction: horizontal or vertical guillotine cut.
        # Pick whichever produces the larger single remainder rectangle.
        if right_w > 1e-9 and bottom_h > 1e-9:
            # Option A: horizontal split — one rect to the right, one below full width
            area_a = max(right_w * h, r.width * bottom_h)
            # Option B: vertical split — one rect below, one to the right full height
            area_b = max(w * bottom_h, right_w * r.height)

            if area_a >= area_b:
                # Horizontal split
                self.free_rects.append(FreeRect(r.x + w + self.kerf, r.y, right_w, h))
                self.free_rects.append(FreeRect(r.x, r.y + h + self.kerf, r.width, bottom_h))
            else:
                # Vertical split
                self.free_rects.append(FreeRect(r.x, r.y + h + self.kerf, w, bottom_h))
                self.free_rects.append(FreeRect(r.x + w + self.kerf, r.y, right_w, r.height))
        elif right_w > 1e-9:
            self.free_rects.append(FreeRect(r.x + w + self.kerf, r.y, right_w, r.height))
        elif bottom_h > 1e-9:
            self.free_rects.append(FreeRect(r.x, r.y + h + self.kerf, r.width, bottom_h))


COLUMN_ALIASES = {
    "name": "name", "part": "name", "label": "name",
    "width": "width", "w": "width",
    "height": "height", "h": "height", "length": "height",
    "qty": "qty", "quantity": "qty", "count": "qty",
    "thickness": "thickness", "thick": "thickness", "thk": "thickness",
}


def _detect_header(row):
    """If row looks like a header, return a column-name-to-index mapping."""
    cols = {}
    for i, cell in enumerate(row):
        key = cell.strip().lower()
        if key in COLUMN_ALIASES:
            cols[COLUMN_ALIASES[key]] = i
    if "name" in cols and "width" in cols and "height" in cols:
        return cols
    return None


def parse_input(filepath):
    """Parse a CSV cut list file into a list of Parts."""
    parts = []
    with open(filepath, newline="") as f:
        reader = csv.reader(f)
        col_map = None
        for row in reader:
            if not row or row[0].strip().startswith("#"):
                continue
            row = [c.strip() for c in row]
            # Check first data row for a header
            if col_map is None:
                col_map = _detect_header(row)
                if col_map is not None:
                    continue  # skip header row
                # No header — assume positional: name, width, height, qty, thickness
                col_map = {"name": 0, "width": 1, "height": 2, "qty": 3, "thickness": 4}
            try:
                name = row[col_map["name"]]
                width = float(row[col_map["width"]])
                height = float(row[col_map["height"]])
                qty = int(row[col_map["qty"]]) if "qty" in col_map and col_map["qty"] < len(row) and row[col_map["qty"]] else 1
                thickness = float(row[col_map["thickness"]]) if "thickness" in col_map and col_map["thickness"] < len(row) and row[col_map["thickness"]] else 0
            except (IndexError, ValueError) as e:
                print(f"Skipping malformed row: {row} ({e})", file=sys.stderr)
                continue
            parts.append(Part(name, width, height, qty, thickness))
    return parts


def expand_parts(parts, oversize=0.0):
    """Expand qty into individual pieces, sorted largest-first."""
    pieces = []
    for p in parts:
        for i in range(p.qty):
            label = f"{p.name}" if p.qty == 1 else f"{p.name} #{i + 1}"
            pieces.append((label, p.width, p.height, p.width + oversize, p.height + oversize))
    # Sort by longest dimension descending (using cut size)
    pieces.sort(key=lambda p: max(p[3], p[4]), reverse=True)
    return pieces


def optimize(parts, sheet_w, sheet_h, kerf, oversize=0.0):
    """Pack parts into sheets using guillotine best-area-fit."""
    pieces = expand_parts(parts, oversize)
    sheets = []

    for name, final_w, final_h, cut_w, cut_h in pieces:
        best_sheet = None
        best_result = None

        # Try to fit in existing sheets (using oversized dimensions)
        for si, sheet in enumerate(sheets):
            result = sheet.try_place(cut_w, cut_h)
            if result is not None:
                if best_result is None or result[2] < best_result[2]:
                    best_sheet = si
                    best_result = result

        if best_sheet is not None and best_result is not None:
            ri, rotated, _ = best_result
            sheets[best_sheet].place(name, cut_w, cut_h, ri, rotated, final_w, final_h)
        else:
            # Need a new sheet
            s = Sheet(sheet_w, sheet_h, kerf)
            result = s.try_place(cut_w, cut_h)
            if result is None:
                print(f"ERROR: '{name}' ({cut_w} x {cut_h}) doesn't fit on a {sheet_w} x {sheet_h} sheet!", file=sys.stderr)
                sys.exit(1)
            ri, rotated, _ = result
            s.place(name, cut_w, cut_h, ri, rotated, final_w, final_h)
            sheets.append(s)

    return sheets


def render_ascii(sheet, cols=72, rows=24):
    """Render an ASCII diagram of a sheet layout."""
    grid = [[" "] * cols for _ in range(rows)]
    labels = []

    for idx, p in enumerate(sheet.placements):
        label = chr(ord("A") + idx) if idx < 26 else str(idx)
        labels.append((label, p))

        # Map placement coords to grid coords
        x0 = int(p.x / sheet.width * cols)
        y0 = int(p.y / sheet.height * rows)
        x1 = int((p.x + p.width) / sheet.width * cols)
        y1 = int((p.y + p.height) / sheet.height * rows)

        x0 = max(0, min(x0, cols - 1))
        x1 = max(0, min(x1, cols))
        y0 = max(0, min(y0, rows - 1))
        y1 = max(0, min(y1, rows))

        for r in range(y0, y1):
            for c in range(x0, x1):
                if r == y0 or r == y1 - 1 or c == x0 or c == x1 - 1:
                    grid[r][c] = "."
                else:
                    grid[r][c] = label

    border_top = "+" + "-" * cols + "+"
    lines = [border_top]
    for row in grid:
        lines.append("|" + "".join(row) + "|")
    lines.append(border_top)
    return lines, labels


def suggest_cuts(sheet):
    """Suggest an ordered cut sequence to minimize handling.

    Groups cuts by Y-coordinate (horizontal strips first), then
    vertical cuts within each strip.
    """
    cuts = []
    # Collect all unique horizontal and vertical cut lines
    h_cuts = set()
    v_cuts_by_band = {}

    for p in sheet.placements:
        bottom = p.y + p.height
        if bottom < sheet.height - 1e-9:
            h_cuts.add(bottom)
        right = p.x + p.width
        if right < sheet.width - 1e-9:
            # Track which horizontal band this vertical cut belongs to
            band = round(p.y, 4)
            v_cuts_by_band.setdefault(band, set()).add(right)

    step = 1
    for y in sorted(h_cuts):
        cuts.append(f"  {step}. Horizontal cut at {y}\" from top edge")
        step += 1
    for band_y in sorted(v_cuts_by_band):
        for x in sorted(v_cuts_by_band[band_y]):
            cuts.append(f"  {step}. Vertical cut at {x}\" from left edge (in strip at y={band_y}\")")
            step += 1

    return cuts


def print_results(sheets, sheet_w, sheet_h, oversize=0.0, thickness_label=None):
    """Print formatted results with ASCII diagrams."""
    total_parts = sum(len(s.placements) for s in sheets)
    total_area = sheet_w * sheet_h * len(sheets)
    used_area = sum(s.used_area() for s in sheets)
    waste_pct = (1 - used_area / total_area) * 100 if total_area else 0

    print(f"\n{'=' * 60}")
    title = "CUT LIST OPTIMIZATION RESULTS"
    if thickness_label:
        title += f" — {thickness_label}"
    print(f"  {title}")
    print(f"{'=' * 60}")
    IN2CM = 2.54
    print(f"  Sheet size:    {sheet_w}\" x {sheet_h}\" ({sheet_w * IN2CM:.1f} x {sheet_h * IN2CM:.1f} cm)")
    if thickness_label:
        print(f"  Thickness:     {thickness_label}")
    print(f"  Sheets needed: {len(sheets)}")
    print(f"  Total parts:   {total_parts}")
    print(f"  Total waste:   {waste_pct:.1f}%")
    if oversize:
        print(f"  Oversize:      +{oversize}\" per part (trim to final size)")
    print(f"{'=' * 60}")

    for si, sheet in enumerate(sheets):
        print(f"\n--- Sheet {si + 1} of {len(sheets)} (waste: {sheet.waste_pct():.1f}%) ---\n")

        # Part list
        lines, labels = render_ascii(sheet)
        print("  Parts:")
        for label, p in labels:
            rot = " (rotated)" if p.rotated else ""
            if oversize:
                print(f"    [{label}] {p.name}: cut {p.width}\" x {p.height}\" ({p.width * IN2CM:.1f} x {p.height * IN2CM:.1f} cm), trim to {p.final_width}\" x {p.final_height}\" ({p.final_width * IN2CM:.1f} x {p.final_height * IN2CM:.1f} cm){rot}")
            else:
                print(f"    [{label}] {p.name}: {p.width}\" x {p.height}\" ({p.width * IN2CM:.1f} x {p.height * IN2CM:.1f} cm){rot}")

        # ASCII diagram
        print()
        for line in lines:
            print("  " + line)

        # Cut sequence
        cuts = suggest_cuts(sheet)
        if cuts:
            print(f"\n  Cut sequence:")
            for c in cuts:
                print(c)

    print()


PASTEL_COLORS = [
    (173, 216, 230),  # light blue
    (255, 218, 185),  # peach
    (144, 238, 144),  # light green
    (255, 255, 186),  # light yellow
    (221, 160, 221),  # plum
    (255, 182, 193),  # light pink
    (176, 224, 230),  # powder blue
    (219, 219, 112),  # light goldenrod
]


def render_pdf(all_sheets, sheet_w, sheet_h, oversize, filepath):
    """Render cut layout diagrams to a PDF file, one page per sheet."""
    try:
        from fpdf import FPDF
    except ImportError:
        print("ERROR: fpdf2 is required for PDF output. Install with: pip install fpdf2", file=sys.stderr)
        sys.exit(1)

    pdf = FPDF(orientation="L", unit="pt", format="letter")
    page_w, page_h = 792, 612  # landscape letter in points
    margin = 36
    legend_h = 120  # space reserved for legend at bottom
    draw_w = page_w - 2 * margin
    draw_h = page_h - 2 * margin - legend_h

    # Render the sheet rotated 90° so the long edge goes horizontal
    render_w, render_h = sheet_h, sheet_w  # swap axes for display
    scale = min(draw_w / render_w, draw_h / render_h)
    scaled_w = render_w * scale
    scaled_h = render_h * scale
    ox = margin + (draw_w - scaled_w) / 2  # center horizontally
    oy = margin

    for thickness_label, sheets in all_sheets:
      for si, sheet in enumerate(sheets):
        pdf.add_page()

        # Watermark — 70s corporate logotype style, tiled rows
        wm_text = "BickfordSoft"
        wm_font_size = 40
        wm_spacing = 5  # extra pts between characters
        wm_gap = 40  # gap between repetitions within a row
        wm_row_spacing = 60  # vertical distance between rows
        angle = 25
        cx, cy = page_w / 2, page_h / 2
        pdf.set_font("Helvetica", "B", wm_font_size)
        wm_char_widths = [pdf.get_string_width(ch) + wm_spacing for ch in wm_text]
        wm_single_w = sum(wm_char_widths) - wm_spacing + wm_gap
        # Need enough width to cover the diagonal of the page
        diag = math.sqrt(page_w ** 2 + page_h ** 2)
        reps = int(diag / wm_single_w) + 2
        num_rows = int(diag / wm_row_spacing) + 2
        pdf.set_text_color(220, 220, 220)
        pdf.set_auto_page_break(False)
        with pdf.rotation(angle=angle, x=cx, y=cy):
            for row in range(num_rows):
                row_y = cy - (num_rows / 2) * wm_row_spacing + row * wm_row_spacing
                row_start_x = cx - (reps / 2) * wm_single_w
                for rep in range(reps):
                    cursor_x = row_start_x + rep * wm_single_w
                    for ch in wm_text:
                        pdf.set_xy(cursor_x, row_y - wm_font_size / 2)
                        pdf.cell(pdf.get_string_width(ch), wm_font_size, ch)
                        cursor_x += pdf.get_string_width(ch) + wm_spacing
        pdf.set_auto_page_break(True)

        pdf.set_font("Helvetica", "B", 14)
        pdf.set_text_color(0, 0, 0)
        header = f"Sheet {si + 1} of {len(sheets)}  (waste: {sheet.waste_pct():.1f}%)"
        if thickness_label:
            header += f"  [{thickness_label}]"
        pdf.set_xy(margin, 10)
        pdf.cell(draw_w, 20, header, align="C")

        # Draw sheet outline
        pdf.set_draw_color(0, 0, 0)
        pdf.set_line_width(1)
        pdf.rect(ox, oy, scaled_w, scaled_h)

        labels = []
        for idx, p in enumerate(sheet.placements):
            label = chr(ord("A") + idx) if idx < 26 else str(idx)
            labels.append((label, p))
            color = PASTEL_COLORS[idx % len(PASTEL_COLORS)]

            # 90° clockwise rotation: swap axes
            rx = ox + p.y * scale
            ry = oy + (sheet_w - p.x - p.width) * scale
            rw = p.height * scale
            rh = p.width * scale

            pdf.set_fill_color(*color)
            pdf.set_draw_color(0, 0, 0)
            pdf.set_line_width(0.5)
            pdf.rect(rx, ry, rw, rh, "DF")

            # Label centered in rectangle
            pdf.set_font("Helvetica", "B", 16 if min(rw, rh) > 30 else 10)
            pdf.set_text_color(0, 0, 0)
            pdf.set_xy(rx, ry + rh / 2 - 8)
            pdf.cell(rw, 16, label, align="C")

            # Dimension text below label
            dim_text = f"{p.width}x{p.height}"
            pdf.set_font("Helvetica", "", 7 if min(rw, rh) > 20 else 5)
            pdf.set_xy(rx, ry + rh / 2 + 4)
            pdf.cell(rw, 10, dim_text, align="C")

        # Legend
        legend_y = oy + scaled_h + 12
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(0, 0, 0)
        pdf.set_xy(margin, legend_y)
        pdf.cell(100, 12, "Parts Legend:")
        legend_y += 14

        col_w = 350
        cols = max(1, int(draw_w // col_w))
        pdf.set_font("Helvetica", "", 8)
        for i, (label, p) in enumerate(labels):
            col = i % cols
            row = i // cols
            lx = margin + col * col_w
            ly = legend_y + row * 12
            rot = " (rot)" if p.rotated else ""
            cm = 2.54
            if oversize:
                txt = f"[{label}] {p.name}: cut {p.width}\"x{p.height}\" ({p.width*cm:.1f}x{p.height*cm:.1f}cm), trim to {p.final_width}\"x{p.final_height}\" ({p.final_width*cm:.1f}x{p.final_height*cm:.1f}cm){rot}"
            else:
                txt = f"[{label}] {p.name}: {p.width}\"x{p.height}\" ({p.width*cm:.1f}x{p.height*cm:.1f}cm){rot}"
            pdf.set_xy(lx, ly)
            pdf.cell(col_w, 10, txt)

    pdf.output(filepath)


def parse_sheet_size(s):
    """Parse a sheet size string like '48x96' into (width, height)."""
    parts = s.lower().split("x")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"Sheet size must be WxH, got '{s}'")
    return float(parts[0]), float(parts[1])


def main():
    parser = argparse.ArgumentParser(
        description="Optimize cut lists for plywood sheet goods.",
        epilog="Example: python cutlist.py parts.csv --kerf 0.125 --sheet 48x96",
    )
    parser.add_argument("input", help="Path to cut list CSV file (name, width, height, qty, thickness)")
    parser.add_argument("--kerf", type=float, default=0.125, help="Saw blade kerf width in inches (default: 0.125)")
    parser.add_argument("--sheet", default="48x96", help="Sheet dimensions as WxH in inches (default: 48x96 = 4ft x 8ft)")
    parser.add_argument("--oversize", type=float, default=0.0, help="Extra material per part in inches for rough cutting (default: 0)")
    parser.add_argument("--pdf", metavar="FILE", help="Output a PDF diagram to FILE")

    args = parser.parse_args()
    sheet_w, sheet_h = parse_sheet_size(args.sheet)

    parts = parse_input(args.input)
    if not parts:
        print("No parts found in input file.", file=sys.stderr)
        sys.exit(1)

    # Group parts by thickness
    from collections import OrderedDict
    groups = OrderedDict()
    for p in parts:
        groups.setdefault(p.thickness, []).append(p)

    all_sheets = []
    for thickness, group_parts in groups.items():
        thickness_label = f"{thickness}mm" if thickness else None
        sheets = optimize(group_parts, sheet_w, sheet_h, args.kerf, args.oversize)
        print_results(sheets, sheet_w, sheet_h, args.oversize, thickness_label)
        all_sheets.append((thickness_label, sheets))

    if args.pdf:
        render_pdf(all_sheets, sheet_w, sheet_h, args.oversize, args.pdf)
        print(f"PDF written to {args.pdf}")


if __name__ == "__main__":
    main()
