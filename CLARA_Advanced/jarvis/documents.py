"""Creates TXT, MD, CSV, DOCX, XLSX and PDF files, then reopens them to prove the content is there."""
import csv
import io
import re
from pathlib import Path

FORMATS = {"txt", "md", "csv", "docx", "xlsx", "pdf"}
ALIASES = {"word": "docx", "word document": "docx", "text": "txt", "text file": "txt", "markdown": "md",
           "excel": "xlsx", "spreadsheet": "xlsx", "notepad": "txt"}


OPENABLE = {".txt", ".md", ".csv", ".docx", ".xlsx", ".pdf", ".png", ".jpg", ".pptx"}  # never programs or scripts


class SaveError(OSError):
    pass


def format_of(word: str) -> str:
    word = word.lower().strip(". ")
    word = ALIASES.get(word, word)
    if word not in FORMATS:
        raise SaveError(f"I cannot create {word} files. I can create: {', '.join(sorted(FORMATS))}.")
    return word


def _lines(content: str):
    for raw in content.splitlines():
        line = raw.rstrip()
        if m := re.match(r"(#{1,3})\s+(.*)", line):
            yield "h", len(m[1]), m[2]
        elif m := re.match(r"\s*[-*]\s+(.*)", line):
            yield "b", 0, m[1]
        elif line.strip():
            yield "p", 0, line.strip()


def _rows(content: str) -> list:
    return [[c.strip() for c in line.strip("|").split("|" if "|" in line else ",")]
            for line in content.splitlines() if line.strip() and not re.fullmatch(r"[\s|:-]+", line)]


def save(path: Path, content: str, fmt: str, title: str = "") -> Path:
    path = Path(path)
    if not path.parent.is_dir():
        raise SaveError(f"The folder {path.parent} does not exist.")
    try:
        if fmt in ("txt", "md"):
            path.write_text((f"# {title}\n\n" if title and fmt == "md" else "") + content, encoding="utf-8")
        elif fmt == "csv":
            with path.open("w", newline="", encoding="utf-8") as file:
                csv.writer(file).writerows(_rows(content))
        elif fmt == "docx":
            import docx

            doc = docx.Document()
            if title and not content.lstrip().startswith("#"):
                doc.add_heading(title, 0)
            for kind, level, text in _lines(content):
                (doc.add_heading(text, level) if kind == "h" else
                 doc.add_paragraph(text, style="List Bullet") if kind == "b" else doc.add_paragraph(text))
            doc.save(str(path))
        elif fmt == "xlsx":
            import openpyxl

            book = openpyxl.Workbook()
            for row in _rows(content):
                book.active.append(row)
            book.save(str(path))
        elif fmt == "pdf":
            from fpdf import FPDF

            pdf = FPDF()
            pdf.add_page()
            fix = lambda t: t.encode("latin-1", "replace").decode("latin-1")  # the built-in PDF font is Latin-1
            if title:
                pdf.set_font("Helvetica", "B", 18)
                pdf.multi_cell(0, 10, fix(title), new_x="LMARGIN", new_y="NEXT")
            for kind, level, text in _lines(content):
                pdf.set_font("Helvetica", "B" if kind == "h" else "", 15 - 2 * level if kind == "h" else 11)
                pdf.multi_cell(0, 7, fix(("- " if kind == "b" else "") + text), new_x="LMARGIN", new_y="NEXT")
            pdf.output(str(path))
    except SaveError:
        raise
    except OSError as error:
        raise SaveError(f"Windows refused the path: {error.strerror or error}") from error
    return path


def read_back(path: Path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix == ".docx":
        import docx

        doc = docx.Document(str(path))
        return "\n".join([p.text for p in doc.paragraphs] +
                         [c.text for t in doc.tables for r in t.rows for c in r.cells])
    if suffix == ".xlsx":
        import openpyxl

        return "\n".join(str(c) for row in openpyxl.load_workbook(str(path)).active.iter_rows(values_only=True)
                         for c in row if c is not None)
    if suffix == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    return Path(path).read_text(encoding="utf-8")


def verify(path: Path, content: str) -> tuple:
    """(ok, evidence): reopen the file and check that the saved words are really in it."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        return False, "the file is missing or empty"
    saved = read_back(path).lower()
    words = list(dict.fromkeys(re.findall(r"[a-z]{4,}", content.lower())))[:60]
    if not words:
        return True, "the file exists and is not empty"
    found = sum(w in saved for w in words)
    return found / len(words) >= 0.9, f"reopened the file: {found} of {len(words)} sample words found"
