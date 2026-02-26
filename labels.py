#!/usr/bin/env python3
"""Generate Avery 5260 label sheets from a cut list file.

Each part instance gets a label showing part name, dimensions in inches
and centimeters, and thickness (if specified).
"""

import argparse
import csv
import sys


# Avery 5260: 30 labels per sheet (3 columns x 10 rows) on US Letter
LABELS_PER_ROW = 3
ROWS_PER_PAGE = 10
LABEL_W = 2.625   # inches
LABEL_H = 1.0     # inches
H_GAP = 0.125     # inches between columns
V_GAP = 0.0       # inches between rows
TOP_MARGIN = 0.5   # inches
LEFT_MARGIN = 0.15625  # inches (5/32")

IN2CM = 2.54
IN2PT = 72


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
    """Parse a CSV cut list file into a list of parts."""
    parts = []
    with open(filepath, newline="") as f:
        reader = csv.reader(f)
        col_map = None
        for row in reader:
            if not row or row[0].strip().startswith("#"):
                continue
            row = [c.strip() for c in row]
            if col_map is None:
                col_map = _detect_header(row)
                if col_map is not None:
                    continue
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
            parts.append((name, width, height, qty, thickness))
    return parts


def expand_parts(parts):
    """Expand qty into individual label entries."""
    labels = []
    for name, width, height, qty, thickness in parts:
        for i in range(qty):
            label = f"{name}" if qty == 1 else f"{name} #{i + 1}"
            labels.append((label, width, height, thickness))
    return labels


def render_labels(labels, filepath):
    """Render labels to a PDF using the Avery 5260 layout."""
    try:
        from fpdf import FPDF
    except ImportError:
        print("ERROR: fpdf2 is required. Install with: pip install fpdf2", file=sys.stderr)
        sys.exit(1)

    pdf = FPDF(orientation="P", unit="in", format="letter")
    pdf.set_auto_page_break(False)
    pdf.set_margins(0, 0, 0)

    labels_per_page = LABELS_PER_ROW * ROWS_PER_PAGE
    num_pages = (len(labels) + labels_per_page - 1) // labels_per_page

    for page in range(num_pages):
        pdf.add_page()
        start = page * labels_per_page

        for i in range(labels_per_page):
            idx = start + i
            if idx >= len(labels):
                break

            col = i % LABELS_PER_ROW
            row = i // LABELS_PER_ROW

            lx = LEFT_MARGIN + col * (LABEL_W + H_GAP)
            ly = TOP_MARGIN + row * (LABEL_H + V_GAP)

            name, width, height, thickness = labels[idx]

            # Dimension strings
            dim_in = f'{width}" x {height}"'
            dim_cm = f"{width * IN2CM:.1f} x {height * IN2CM:.1f} cm"
            thick_str = f"{thickness:.0f}mm" if thickness else ""

            # Part name (bold, larger)
            pdf.set_font("Helvetica", "B", 9)
            pdf.set_xy(lx + 0.08, ly + 0.1)
            pdf.cell(LABEL_W - 0.16, 0.22, name, align="L")

            # Thickness badge on the right
            if thick_str:
                pdf.set_font("Helvetica", "B", 7)
                badge_w = pdf.get_string_width(thick_str) + 0.1
                pdf.set_xy(lx + LABEL_W - 0.08 - badge_w, ly + 0.1)
                pdf.cell(badge_w, 0.2, thick_str, align="C")

            # Dimensions in inches
            pdf.set_font("Helvetica", "", 8)
            pdf.set_xy(lx + 0.08, ly + 0.38)
            pdf.cell(LABEL_W - 0.16, 0.2, dim_in, align="L")

            # Dimensions in cm
            pdf.set_font("Helvetica", "", 7)
            pdf.set_xy(lx + 0.08, ly + 0.58)
            pdf.cell(LABEL_W - 0.16, 0.2, dim_cm, align="L")

    pdf.output(filepath)


def main():
    parser = argparse.ArgumentParser(
        description="Generate Avery 5260 label sheets from a cut list file.",
        epilog="Example: python labels.py parts.csv -o labels.pdf",
    )
    parser.add_argument("input", help="Path to cut list CSV file (name, width, height, qty, thickness)")
    parser.add_argument("-o", "--output", default="labels.pdf", help="Output PDF path (default: labels.pdf)")

    args = parser.parse_args()

    parts = parse_input(args.input)
    if not parts:
        print("No parts found in input file.", file=sys.stderr)
        sys.exit(1)

    labels = expand_parts(parts)
    render_labels(labels, args.output)
    print(f"{len(labels)} labels across {(len(labels) + 29) // 30} page(s) written to {args.output}")


if __name__ == "__main__":
    main()
