"""Replace selected guide pages from editable text while retaining the other PDF pages."""

import argparse
import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

import pymupdf
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate


PAGE_HEADING = re.compile(r"^# Page ([1-9][0-9]*)$")
VERSION_PATH = Path(__file__).resolve().parent.parent / "bp_app" / "assets" / "app_version.txt"


def read_updates(path):
    pages = {}
    current = None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        match = PAGE_HEADING.fullmatch(line)
        if match:
            current = int(match.group(1))
            if current in pages:
                raise ValueError(f"Page {current} occurs more than once.")
            pages[current] = []
        elif current is None:
            if line.strip():
                raise ValueError("Text appears before the first page heading.")
        else:
            pages[current].append(line)
    if not pages:
        raise ValueError("No replacement pages were found.")
    return pages


def render_page(number, lines, size):
    body = ParagraphStyle(
        "guide-body", fontName="Helvetica", fontSize=9.4, leading=12,
        textColor=colors.HexColor("#203550"), spaceAfter=6,
    )
    heading = ParagraphStyle(
        "guide-heading", parent=body, fontName="Helvetica-Bold", fontSize=16, leading=19, spaceAfter=7,
    )
    subtitle = ParagraphStyle(
        "guide-subtitle", parent=body, fontName="Helvetica-Bold",
        textColor=colors.HexColor("#0096a6"), spaceAfter=12,
    )
    subheading = ParagraphStyle(
        "guide-subheading", parent=body, fontName="Helvetica-Bold", fontSize=10.4,
        leading=13, spaceBefore=4, spaceAfter=3, keepWithNext=True,
    )
    story = []
    paragraph = []

    def flush():
        if paragraph:
            story.append(Paragraph(escape(" ".join(paragraph)), body))
            paragraph.clear()

    for line in lines:
        if line.startswith("## "):
            flush()
            story.append(Paragraph(escape(line[3:]), heading))
            story.append(Paragraph("Updated working draft | Current application build", subtitle))
        elif line.startswith("### "):
            flush()
            story.append(Paragraph(escape(line[4:]), subheading))
        elif line.strip():
            paragraph.append(line.strip())
        else:
            flush()
    flush()
    if not story:
        raise ValueError(f"Page {number} is empty.")

    stream = io.BytesIO()
    document = SimpleDocTemplate(
        stream, pagesize=size, leftMargin=74, rightMargin=64, topMargin=74, bottomMargin=55,
        title="Mea Tabula user guide",
    )

    def footer(canvas, _document):
        canvas.setStrokeColor(colors.HexColor("#0096a6"))
        canvas.line(62, 48, size[0] - 62, 48)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#49677d"))
        canvas.drawString(62, 34, "MEA TABULA  |  PORTABLE BETA EDITION")
        canvas.drawRightString(size[0] - 62, 34, f"PDF page {number}")

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    with pymupdf.open(stream=stream.getvalue(), filetype="pdf") as page:
        if page.page_count != 1:
            raise ValueError(f"Replacement page {number} does not fit on one page.")
    return stream.getvalue()


def update_cover_version(document):
    version = VERSION_PATH.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version):
        raise ValueError("The application version file is invalid.")
    page = document[0]
    matches = page.search_for("POC-002")
    if len(matches) != 1:
        raise ValueError("The original guide cover must contain exactly one POC-002 label.")
    rect = matches[0]
    spans = [
        span for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])
        for span in line["spans"] if "POC-002" in span["text"]
    ]
    if len(spans) != 1:
        raise ValueError("The original guide cover version label has an unexpected layout.")
    span = spans[0]
    label = f"Version {version}"
    if rect.x0 + pymupdf.get_text_length(label, fontname="hebo", fontsize=span["size"]) > page.rect.width - 62:
        raise ValueError("The application version is too long for the guide cover.")
    page.add_redact_annot(rect, fill=(1, 1, 1))
    page.apply_redactions(images=0, graphics=0)
    color = tuple(((span["color"] >> shift) & 255) / 255 for shift in (16, 8, 0))
    page.insert_text((rect.x0, span["origin"][1]), label, fontname="hebo", fontsize=span["size"], color=color)


def remove_old_guide_labels(document):
    page = document[1]
    note = page.search_for("The original cover and Sections 1-4 retain their original page markings and text.")
    if len(note) != 2:
        raise ValueError("The original guide contents note has an unexpected layout.")
    for rect in note:
        page.add_redact_annot(rect, fill=(1, 1, 1))
    page.apply_redactions(images=0, graphics=0)

    for page in document:
        for label in ("ACCEPTED WORKING DRAFT", "UPDATED WORKING DRAFT"):
            matches = [rect for rect in page.search_for("| " + label) if rect.y0 > page.rect.height - 60]
            if len(matches) > 1:
                raise ValueError("The original guide has multiple draft labels in one footer.")
            if matches:
                page.add_redact_annot(matches[0], fill=(1, 1, 1))
        page.apply_redactions(images=0, graphics=0)


def update(source, updates, destination):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("The original guide must not be overwritten.")
    replacements = read_updates(updates)
    with pymupdf.open(source) as document:
        toc = document.get_toc()
        for number, lines in sorted(replacements.items()):
            if number > document.page_count:
                raise ValueError(f"Page {number} is outside the original guide.")
            page = document[number - 1]
            replacement = render_page(number, lines, (page.rect.width, page.rect.height))
            with pymupdf.open(stream=replacement, filetype="pdf") as replacement_document:
                document.delete_page(number - 1)
                document.insert_pdf(replacement_document, start_at=number - 1)
        update_cover_version(document)
        remove_old_guide_labels(document)
        document.set_toc(toc)
        document.save(destination, garbage=4, deflate=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original bookmarked guide PDF")
    parser.add_argument("updates", type=Path, help="Markdown replacement pages")
    parser.add_argument("destination", type=Path, help="Updated PDF (not the original)")
    args = parser.parse_args()
    update(args.source, args.updates, args.destination)
