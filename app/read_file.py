"""Short-lived Linux parser. Receives file bytes on stdin, never a filesystem path."""

import io
import json
import logging
import resource
import sys
import zipfile
from pathlib import PurePosixPath

MAX_TEXT = 200_000


def pdf(raw):
    from pypdf import PdfReader

    if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-4096:]:
        raise ValueError()
    doc = PdfReader(io.BytesIO(raw))
    if doc.is_encrypted or len(doc.pages) > 80:
        raise ValueError()
    for n, page in enumerate(doc.pages, 1):
        yield (
            f"Page {n}",
            page.extract_text(extraction_mode="layout") or page.extract_text() or "",
        )


def docx(raw):
    from defusedxml.ElementTree import fromstring

    if not raw.startswith(b"PK\x03\x04"):
        raise ValueError()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        if len(entries) > 512 or sum(i.file_size for i in entries) > 24 * 1024**2:
            raise ValueError()
        seen = set()
        for entry in entries:
            name = entry.filename.lower()
            if (
                entry.flag_bits & 1
                or name in seen
                or name.startswith("/")
                or "\\" in name
                or ".." in PurePosixPath(name).parts
                or "vbaproject" in name
                or name.startswith(("word/embeddings/", "word/activex/"))
            ):
                raise ValueError()
            seen.add(name)
        types = fromstring(z.read("[Content_Types].xml"), forbid_dtd=True)
        if not any(
            t.get("PartName") == "/word/document.xml"
            and t.get("ContentType")
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
            for t in types
        ):
            raise ValueError()
        xml = fromstring(z.read("word/document.xml"), forbid_dtd=True)
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def text(node):
        return "".join(
            t.text or "" if t.tag == w + "t" else " "
            for t in node.iter()
            if t.tag in (w + "t", w + "tab", w + "br")
        ).strip()

    paragraph = table = 0
    for node in xml.find(w + "body"):
        if node.tag == w + "p":
            paragraph += 1
            yield f"Paragraph {paragraph}", text(node)
        elif node.tag == w + "tbl":
            table += 1
            header = []
            for n, row in enumerate(node.findall(w + "tr"), 1):
                cells = [
                    " ".join(text(p) for p in c.iter(w + "p")).strip()
                    for c in row.findall(w + "tc")
                ]
                if not any(cells):
                    continue
                if n == 1:
                    header = cells
                elif len(header) == len(cells):
                    cells = [f"{label}: {v}" if label else v for label, v in zip(header, cells)]
                yield f"Table {table}, row {n}", " | ".join(cells)


def main():
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    logging.disable(logging.CRITICAL)
    raw = sys.stdin.buffer.read(5 * 1024**2 + 1)
    records = []
    size = 0
    for label, body in (pdf if sys.argv[1] == "pdf" else docx)(raw):
        body = body.strip()
        if not body:
            continue
        size += len(body)
        if size > MAX_TEXT or len(records) >= 160:
            raise ValueError()
        records.append([label, body])
    print(json.dumps(records, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(2)
