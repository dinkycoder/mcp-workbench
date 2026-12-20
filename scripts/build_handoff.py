"""Build the hand-off package: refresh the Markdown, then render DOCX and PDF.

    python scripts/build_handoff.py            # refresh + render
    python scripts/build_handoff.py --no-pandoc  # force the pure-Python renderers

Steps
1. Section 7 (tests) and Section 8 (appendix) of
   ``docs/handoff/MCP_Workbench_Handoff.md`` are regenerated from the real files
   between ``<!-- BEGIN:... -->`` / ``<!-- END:... -->`` markers, so the document
   can never drift from the code.
2. DOCX: pandoc if installed, otherwise python-docx.
   PDF: pandoc if it has a PDF engine, otherwise fpdf2.
   Code blocks are monospaced in every renderer.

python-docx and fpdf2 are dev-only dependencies (``requirements-dev.lock``).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDOFF_DIR = ROOT / "docs" / "handoff"
SOURCE_MD = HANDOFF_DIR / "MCP_Workbench_Handoff.md"
OUT_DOCX = HANDOFF_DIR / "MCP_Workbench_Handoff.docx"
OUT_PDF = HANDOFF_DIR / "MCP_Workbench_Handoff.pdf"

TEST_FILES = [
    "tests/__init__.py",
    "tests/conftest.py",
    "tests/e2e_helpers.py",
    "tests/test_glossary.py",
    "tests/test_e2e_stdio.py",
    "tests/test_e2e_http.py",
    "tests/test_trace.py",
    "tests/test_server_status.py",
    "tests/test_scenario.py",
    "tests/fake_llm.py",
    "tests/test_llm.py",
    "tests/test_gateway.py",
    "tests/test_approval_trace.py",
    "tests/test_ui.py",
]

APPENDIX_FILES = [
    ".gitignore",
    "pyproject.toml",
    "requirements.lock",
    "requirements-dev.lock",
    "requirements-llm.lock",
    "workbench/__init__.py",
    "workbench/__main__.py",
    "workbench/netutil.py",
    "workbench/server/__init__.py",
    "workbench/server/__main__.py",
    "workbench/server/app.py",
    "workbench/server/glossary.py",
    "workbench/server/glossary.json",
    "workbench/server/status.py",
    "workbench/client/__init__.py",
    "workbench/client/__main__.py",
    "workbench/client/connection.py",
    "workbench/trace/__init__.py",
    "workbench/trace/__main__.py",
    "workbench/trace/recorder.py",
    "workbench/trace/chain.py",
    "workbench/trace/transport.py",
    "workbench/scenario/__init__.py",
    "workbench/scenario/world.py",
    "workbench/scenario/fusion.py",
    "workbench/scenario/agents.py",
    "workbench/scenario/policy.py",
    "workbench/scenario/vignette.py",
    "workbench/scenario/hops.py",
    "workbench/scenario/processes.py",
    "workbench/scenario/llm.py",
    "workbench/scenario/driver.py",
    "workbench/scenario/identity.py",
    "workbench/scenario/acl.py",
    "workbench/scenario/gateway.py",
    "workbench/scenario/probes.py",
    "workbench/scenario/approval.py",
    "workbench/scenario/runner.py",
    "workbench/scenario/__main__.py",
    "workbench/ui/__init__.py",
    "workbench/ui/app.py",
    "workbench/ui/static/index.html",
    "workbench/ui/static/style.css",
    "workbench/ui/static/app.js",
    "scripts/smoke_inmemory.py",
    "scripts/build_handoff.py",
    "README.md",
]

LANGS = {".py": "python", ".json": "json", ".toml": "toml", ".html": "html", ".css": "css", ".js": "javascript", ".md": "markdown"}


# ---------------------------------------------------------------------------
# 1. Refresh the generated sections
# ---------------------------------------------------------------------------


def fenced(path: str) -> str:
    """A file as a fenced code block, with a fence longer than any backticks inside it."""
    text = (ROOT / path).read_text(encoding="utf-8").rstrip("\n")
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    lang = LANGS.get(Path(path).suffix, "text")
    if text == "":
        text = "# (empty file)"
    return f"{fence}{lang}\n{text}\n{fence}"


def render_files(paths: list[str]) -> str:
    """One level-3 heading plus a fenced block per file."""
    return "\n\n".join(f"### `{path}`\n\n{fenced(path)}" for path in paths)


def replace_between(text: str, name: str, body: str) -> str:
    begin, end = f"<!-- BEGIN:{name} -->", f"<!-- END:{name} -->"
    start, stop = text.index(begin) + len(begin), text.index(end)
    return text[:start] + "\n\n" + body + "\n\n" + text[stop:]


def refresh_markdown() -> str:
    text = SOURCE_MD.read_text(encoding="utf-8")
    text = replace_between(text, "TESTS", render_files(TEST_FILES))
    appendix = render_files(APPENDIX_FILES) + "\n\nThe test files are listed verbatim in Section 7."
    text = replace_between(text, "APPENDIX", appendix)
    SOURCE_MD.write_text(text, encoding="utf-8", newline="\n")
    return text


# ---------------------------------------------------------------------------
# 2. A small Markdown block parser for the pure-Python renderers
# ---------------------------------------------------------------------------


@dataclass
class Block:
    kind: str  # heading | code | table | bullet | number | para | rule
    text: str = ""
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)


def parse_markdown(text: str) -> list[Block]:
    lines = text.splitlines()
    blocks: list[Block] = []
    i = 0
    para: list[str] = []

    def flush() -> None:
        if para:
            blocks.append(Block("para", " ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        fence = re.match(r"^(`{3,})", stripped)
        if fence:
            flush()
            marker = fence.group(1)
            body = []
            i += 1
            while i < len(lines) and lines[i].strip() != marker:
                body.append(lines[i])
                i += 1
            blocks.append(Block("code", "\n".join(body)))
        elif stripped.startswith("<!--"):
            flush()
        elif m := re.match(r"^(#{1,6})\s+(.*)", line):
            flush()
            blocks.append(Block("heading", m.group(2).strip(), level=len(m.group(1))))
        elif stripped == "---":
            flush()
            blocks.append(Block("rule"))
        elif stripped.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = lines[i].strip()
                if not re.match(r"^\|[\s\-:|]+\|$", row):
                    cells = re.split(r"(?<!\\)\|", row.strip("|"))
                    rows.append([c.strip().replace("\\|", "|") for c in cells])
                i += 1
            blocks.append(Block("table", rows=rows))
            continue
        elif m := re.match(r"^\s*[*-]\s+(.*)", line):
            flush()
            item = [m.group(1)]
            while i + 1 < len(lines) and lines[i + 1].startswith("  ") and lines[i + 1].strip() and not re.match(r"^\s*[*-]\s", lines[i + 1]):
                i += 1
                item.append(lines[i].strip())
            blocks.append(Block("bullet", " ".join(item)))
        elif m := re.match(r"^\s*(\d+)\.\s+(.*)", line):
            flush()
            item = [m.group(2)]
            while i + 1 < len(lines) and lines[i + 1].startswith("   ") and lines[i + 1].strip():
                i += 1
                item.append(lines[i].strip())
            blocks.append(Block("number", " ".join(item), level=int(m.group(1))))
        elif stripped == "":
            flush()
        else:
            para.append(line)
        i += 1
    flush()
    return blocks


INLINE = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*)")


def inline_runs(text: str) -> list[tuple[str, str]]:
    """Split text into (style, text) runs: style is 'code', 'bold' or ''."""
    runs = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("`") and part.endswith("`"):
            runs.append(("code", part[1:-1]))
        elif part.startswith("**") and part.endswith("**"):
            runs.append(("bold", part[2:-2]))
        else:
            # *italic* has no special style here; drop the asterisks.
            runs.append(("", re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?!\*)", r"\1", part).replace("\\|", "|")))
    return runs


# ---------------------------------------------------------------------------
# 3a. DOCX with python-docx
# ---------------------------------------------------------------------------


def build_docx_python(blocks: list[Block], out: Path) -> None:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)

    def add_runs(paragraph, text: str) -> None:
        for style, chunk in inline_runs(text):
            run = paragraph.add_run(chunk)
            if style == "code":
                run.font.name = "Consolas"
                run.font.size = Pt(9.5)
            elif style == "bold":
                run.bold = True

    for block in blocks:
        if block.kind == "heading":
            doc.add_heading(block.text.replace("`", ""), level=min(block.level, 4))
        elif block.kind == "para":
            add_runs(doc.add_paragraph(), block.text)
        elif block.kind == "bullet":
            add_runs(doc.add_paragraph(style="List Bullet"), block.text)
        elif block.kind == "number":
            add_runs(doc.add_paragraph(style="List Number"), block.text)
        elif block.kind == "code":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(6)
            run = p.add_run(block.text)
            run.font.name = "Consolas"
            run.font.size = Pt(8)
        elif block.kind == "table" and block.rows:
            width = max(len(r) for r in block.rows)
            table = doc.add_table(rows=0, cols=width)
            table.style = "Table Grid"
            for r, row in enumerate(block.rows):
                cells = table.add_row().cells
                for c in range(width):
                    para = cells[c].paragraphs[0]
                    add_runs(para, row[c] if c < len(row) else "")
                    for run in para.runs:
                        run.font.size = Pt(8.5)
                        if r == 0:
                            run.bold = True
        elif block.kind == "rule":
            doc.add_paragraph()
    doc.save(str(out))


# ---------------------------------------------------------------------------
# 3b. PDF with fpdf2
# ---------------------------------------------------------------------------

FONT_CANDIDATES = {
    "sans": [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    "sans_bold": [
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "mono": [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ],
}

ASCII_FALLBACK = {"\u2192": "->", "\u2190": "<-", "\u2014": "-", "\u2013": "-", "\u201c": '"', "\u201d": '"', "\u2019": "'", "\u2018": "'", "\u2026": "..."}


def _first_existing(paths: list[str]) -> str | None:
    return next((p for p in paths if Path(p).exists()), None)


def build_pdf_python(blocks: list[Block], out: Path) -> None:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)

    sans, sans_bold, mono = (_first_existing(FONT_CANDIDATES[k]) for k in ("sans", "sans_bold", "mono"))
    unicode_ok = bool(sans and mono)
    if unicode_ok:
        pdf.add_font("Body", "", sans)
        pdf.add_font("Body", "B", sans_bold or sans)
        pdf.add_font("Mono", "", mono)
        body, code = "Body", "Mono"
    else:  # core PDF fonts: Latin-1 only
        body, code = "Helvetica", "Courier"

    def clean(text: str) -> str:
        if unicode_ok:
            return text
        for k, v in ASCII_FALLBACK.items():
            text = text.replace(k, v)
        return text.encode("latin-1", "replace").decode("latin-1")

    def plain(text: str) -> str:
        return clean("".join(chunk for _, chunk in inline_runs(text)))

    def markdown_line(text: str, size: float, indent: float = 0) -> None:
        """Write one paragraph run by run: **bold** in bold, `code` in the mono font."""
        old_margin = pdf.l_margin
        pdf.set_left_margin(old_margin + indent)
        pdf.set_x(pdf.l_margin)
        line_height = size * 0.5
        for style, chunk in inline_runs(text):
            if style == "code":
                pdf.set_font(code, "", size * 0.9)
            else:
                pdf.set_font(body, "B" if style == "bold" else "", size)
            pdf.write(line_height, clean(chunk))
        pdf.ln(line_height)
        pdf.set_left_margin(old_margin)

    pdf.add_page()
    for block in blocks:
        if block.kind == "heading":
            size = {1: 18, 2: 14, 3: 12}.get(block.level, 11)
            if block.level <= 2 and pdf.get_y() > 200:
                pdf.add_page()
            pdf.ln(3)
            pdf.set_font(body, "B", size)
            pdf.multi_cell(0, size * 0.55, plain(block.text), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(1)
        elif block.kind == "para":
            markdown_line(block.text, 10)
            pdf.ln(1.5)
        elif block.kind in ("bullet", "number"):
            prefix = "- " if block.kind == "bullet" else f"{block.level}. "
            markdown_line(prefix + block.text, 10, indent=4)
        elif block.kind == "code":
            pdf.set_font(code, "", 7.2)
            pdf.set_fill_color(242, 243, 246)
            pdf.ln(1)
            for raw in block.text.split("\n"):
                pdf.multi_cell(0, 3.3, clean(raw.expandtabs(4)) or " ", fill=True, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(2)
        elif block.kind == "table" and block.rows:
            pdf.set_font(body, "", 8)
            width = max(len(r) for r in block.rows)
            try:
                with pdf.table(text_align="LEFT", line_height=3.6, first_row_as_headings=True) as table:
                    for row in block.rows:
                        cells = table.row()
                        for c in range(width):
                            cells.cell(plain(row[c]) if c < len(row) else "")
            except Exception:  # noqa: BLE001 - very wide tables: fall back to text
                for row in block.rows:
                    markdown_line(" | ".join(row), 8)
            pdf.ln(2)
        elif block.kind == "rule":
            pdf.ln(2)
    pdf.output(str(out))


# ---------------------------------------------------------------------------
# 4. pandoc
# ---------------------------------------------------------------------------

PDF_ENGINES = ["xelatex", "lualatex", "pdflatex", "wkhtmltopdf", "weasyprint", "typst"]


def pandoc(source: Path, out: Path, extra: list[str]) -> bool:
    exe = shutil.which("pandoc")
    if not exe:
        return False
    cmd = [exe, str(source), "--from", "gfm", "-o", str(out), *extra]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"pandoc failed ({result.stderr.strip()[:200]}); falling back", file=sys.stderr)
        return False
    return True


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-pandoc", action="store_true", help="Use python-docx and fpdf2 even if pandoc exists.")
    args = parser.parse_args(argv)

    text = refresh_markdown()
    print(f"Refreshed {SOURCE_MD.relative_to(ROOT)} ({len(text.splitlines())} lines)")
    blocks = parse_markdown(text)

    use_pandoc = not args.no_pandoc
    if use_pandoc and pandoc(SOURCE_MD, OUT_DOCX, []):
        print(f"DOCX via pandoc: {OUT_DOCX.relative_to(ROOT)}")
    else:
        build_docx_python(blocks, OUT_DOCX)
        print(f"DOCX via python-docx: {OUT_DOCX.relative_to(ROOT)}")

    engine = next((e for e in PDF_ENGINES if shutil.which(e)), None)
    if use_pandoc and engine and pandoc(SOURCE_MD, OUT_PDF, [f"--pdf-engine={engine}", "-V", "geometry:margin=2cm"]):
        print(f"PDF via pandoc ({engine}): {OUT_PDF.relative_to(ROOT)}")
    else:
        build_pdf_python(blocks, OUT_PDF)
        print(f"PDF via fpdf2: {OUT_PDF.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
