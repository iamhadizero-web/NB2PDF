# nb2pdf — Jupyter Notebook to Professional PDF Agent

Convert any `.ipynb` file into a polished, ready-to-submit PDF report with a single command.

---

## What It Does

`nb2pdf_agent.py` is an AI-powered CLI agent that:

- **Parses** the `.ipynb` JSON structure to extract all three cell types
- **Renders markdown** with heading hierarchy, bold/italic, lists, tables, and inline code
- **Syntax-highlights** Python code cells using a Dracula-inspired dark theme
- **Displays outputs** — printed text, DataFrames, error tracebacks — in styled blocks
- **Embeds images** (matplotlib plots, etc.) at full resolution
- **Generates a single PDF** with a cover page, auto-built Table of Contents, header bar, and numbered footers

---

## Deliverables

| File | Description |
|------|-------------|
| `nb2pdf_agent.py` | Main agent script |
| `README.md` | This file — setup and usage |
| `sample_output.pdf` | Demo PDF generated from `sample_notebook.ipynb` |

---

## Requirements

Python 3.9+ and the following packages:

```
reportlab>=4.0
pygments>=2.15
Pillow>=10.0
```

### Install dependencies

```bash
pip install reportlab pygments Pillow
```

No Jupyter installation required — the agent reads `.ipynb` files directly as JSON.

---

## Usage

### Basic

```bash
python nb2pdf_agent.py notebook.ipynb
```

Output: `notebook.pdf` in the same directory.

### Custom output path

```bash
python nb2pdf_agent.py notebook.ipynb -o reports/my_report.pdf
```

### Add author name (appears in footer)

```bash
python nb2pdf_agent.py notebook.ipynb --author "Jane Doe"
```

### Full example

```bash
python nb2pdf_agent.py data_analysis.ipynb -o submission.pdf --author "Alex Johnson"
```

---

## How It Works — Architecture

```
.ipynb file (JSON)
      │
      ▼
┌─────────────────┐
│  load_notebook  │  ← Reads JSON, extracts cells + metadata
└────────┬────────┘
         │
    ┌────┴────┐
    │         │
    ▼         ▼
markdown    code cells
 cells      + outputs
    │         │
    ▼         ▼
parse_     render_
markdown   code_cell
    │         │
    └────┬────┘
         ▼
  ReportLab Platypus
  story (flowables)
         │
         ▼
  multiBuild PDF
  (two-pass for TOC)
         │
         ▼
  output.pdf ✓
```

### Key components

| Function | Purpose |
|----------|---------|
| `load_notebook()` | Parse `.ipynb` JSON |
| `get_metadata()` | Extract kernel name, language, version |
| `parse_markdown()` | Lightweight markdown → ReportLab flowables |
| `make_code_block()` | Pygments tokenisation → syntax-highlighted Table |
| `make_output_block()` | Styled cell output (text/error) |
| `render_code_cell()` | Combine code + all its outputs |
| `make_cover()` | Full-width cover page with metadata table |
| `NotebookPageTemplate` | Header bar + footer on every page |
| `convert_notebook()` | Orchestrates everything, builds PDF |

---

## PDF Structure

```
Page 1:  Cover (title, kernel, language, date)
Page 2:  Table of Contents  (auto-generated)
Page 3+: Notebook content in order
         ├── Markdown cells → formatted prose
         ├── Code cells     → dark-theme highlighted blocks  [In N:]
         └── Cell outputs   → styled output / error boxes   [Out N:]
```

Every page has:
- **Header**: notebook title + generation date
- **Footer**: author · "Jupyter Notebook Report" · page number

---

## Supported Output Types

| Output type | Rendered as |
|-------------|-------------|
| `stream` (stdout) | Blue-tinted output block |
| `stream` (stderr) | Red-tinted error block |
| `execute_result` text | Output block |
| `display_data` image | Inline image (auto-scaled) |
| `error` traceback | Red error block with ename/evalue |

---

## Limitations

- **LaTeX math** (`$...$`) is passed through as plain text (no MathJax rendering)
- **Interactive widgets** (ipywidgets) are skipped — static outputs only
- Very wide DataFrames may wrap inside output blocks
- Notebooks with thousands of cells may take a few seconds to process

---

## Extending the Agent

### Add a new output MIME type

In `render_code_cell()`, add a new `elif mime in data:` branch inside the `execute_result` handler.

### Change the colour theme

Edit the constants at the top of `nb2pdf_agent.py`:

```python
CODE_BG   = colors.HexColor("#1E1E2E")   # code background
BRAND_BLUE = colors.HexColor("#2563EB")  # heading / accent colour
```

### Use a custom font

Register a TTF font before building the doc:

```python
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
pdfmetrics.registerFont(TTFont("JetBrains", "JetBrainsMono-Regular.ttf"))
```

Then reference `"JetBrains"` in `ParagraphStyle` definitions.

---

## License

MIT — free to use, modify, and distribute.