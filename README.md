# Cut List Optimizer

Minimizes the number of plywood sheets needed using guillotine bin packing, then suggests a cut sequence that minimizes the number of long cuts.

## Usage

```
python cutlist.py parts.csv [options]
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `--sheet WxH` | `48x96` | Sheet dimensions in inches |
| `--kerf N` | `0.125` | Saw blade kerf width in inches |
| `--oversize N` | `0` | Extra material per part for rough cutting |
| `--pdf FILE` | — | Output a PDF diagram |

### Input format

CSV file with a header row and one part per line. Columns can be in any order.

| Column | Required | Default | Description |
|--------|----------|---------|-------------|
| Name | yes | — | Part label |
| Width | yes | — | Width in inches |
| Height | yes | — | Height in inches |
| Quantity | no | 1 | Number of pieces |
| Thickness | no | — | Plywood thickness in mm. Parts with different thicknesses are optimized onto separate sheets. |

Column names are case-insensitive. Aliases are supported (e.g. `Qty` for `Quantity`, `Length` for `Height`, `Thk` for `Thickness`). Lines starting with `#` are comments. If no header is detected, positional order is assumed: name, width, height, qty, thickness.

### Example

```
Name, Width, Height, Quantity, Thickness
Side Panel, 23.5, 30, 4, 18
Shelf, 23.5, 11.75, 8, 18
Back Panel, 24, 30, 2, 12
Door, 12.25, 29.5, 4, 18
Bottom, 23.5, 23.5, 2, 18
Top Rail, 23.5, 3.5, 4, 12
```

```
python cutlist.py example_parts.csv --pdf output.pdf
```

## PDF output

Requires `fpdf2` (`pip install fpdf2`). Terminal output works without it.

Each sheet gets a landscape page with color-coded parts, labels, dimensions, and a parts legend.

## Label generator

`labels.py` generates printable label sheets using the Avery 5260 template (1" x 2-5/8", 30 per page). Each part instance gets a label with the part name, dimensions in inches and cm, and thickness.

```
python labels.py parts.csv -o labels.pdf
```

| Flag | Default | Description |
|------|---------|-------------|
| `-o FILE` | `labels.pdf` | Output PDF path |
