"""Create the offline Help asset from the supplied PDF (requires PyMuPDF)."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import pymupdf


def build(source, destination):
    source = Path(source)
    destination = Path(destination)
    pdf_bytes = source.read_bytes()
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    if not document.page_count:
        raise ValueError("The user guide has no pages.")
    sections = [
        {"title": title, "page": page}
        for level, title, page in document.get_toc()
        if level == 1
    ]
    if not sections:
        raise ValueError("The user guide has no section bookmarks.")
    manifest = {
        "version": 1,
        "pdf_sha256": hashlib.sha256(pdf_bytes).hexdigest(),
        "sections": sections,
        "pages": [page.get_text() for page in document],
    }
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("guide.pdf", pdf_bytes)
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        for number, page in enumerate(document, 1):
            image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
            archive.writestr(f"pages/{number:03d}.png", image.tobytes("png"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="User guide PDF with section bookmarks")
    parser.add_argument("destination", type=Path, help="Output zip file")
    args = parser.parse_args()
    build(args.source, args.destination)
