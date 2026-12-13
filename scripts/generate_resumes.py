#!/usr/bin/env python3
"""Generate the demo resume files (real PDF + DOCX) from plain-text sources.

    resume-sources/*.txt  ->  test-resumes/   (10 files, PDF/DOCX mixed — Act 2)
                          ->  bulk-resumes/   (50 files, PDF/DOCX mixed — Act 3 / 5)

Needs: pip install -r scripts/requirements-dev.txt   (fpdf2 + python-docx)
Output is deterministic, so re-running just rewrites the same files.
"""

import argparse
import re
import sys
from pathlib import Path

import docx
from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent

# Base fonts used by fpdf only cover latin-1; swap typographic characters.
_REPLACEMENTS = {"—": "-", "–": "-", "’": "'", "‘": "'", "“": '"', "”": '"'}


def _latin1(text: str) -> str:
    for src, dst in _REPLACEMENTS.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", "replace").decode("latin-1")


def write_pdf(text: str, path: Path) -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_font("Helvetica", size=11)
    for line in _latin1(text).splitlines():
        # One cell per line keeps section headers on their own line when the
        # PDF is read back by PyPDF2.
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))


def write_docx(text: str, path: Path) -> None:
    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    document.save(str(path))


def vary_name(text: str, index: int) -> str:
    """Give bulk copies distinct candidate names so ranked output is readable."""
    lines = text.splitlines()
    if lines:
        lines[0] = f"{lines[0].strip()} {index:02d}"
    return "\n".join(lines) + "\n"


def build(sources, out_dir: Path, count: int, prefix: str, vary: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{prefix}_*"):
        old.unlink()
    for i in range(count):
        text = sources[i % len(sources)].read_text(encoding="utf-8")
        if vary:
            text = vary_name(text, i + 1)
        stem = f"{prefix}_{i + 1:02d}"
        if i % 2 == 0:
            write_pdf(text, out_dir / f"{stem}.pdf")
        else:
            write_docx(text, out_dir / f"{stem}.docx")
    print(f"[OK] {count} resumes -> {out_dir.relative_to(ROOT)}/")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bulk-count", type=int, default=50)
    args = ap.parse_args()

    sources = sorted(
        p for p in (ROOT / "resume-sources").glob("resume_*.txt") if re.fullmatch(r"resume_\d+\.txt", p.name)
    )
    if not sources:
        sys.exit("[ERROR] No resume-sources/resume_*.txt found")

    build(sources, ROOT / "test-resumes", len(sources), "resume", vary=False)
    build(sources, ROOT / "bulk-resumes", args.bulk_count, "bulk", vary=True)


if __name__ == "__main__":
    main()
