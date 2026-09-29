import sys
from pathlib import Path
from pypdf import PdfReader
from docx import Document


def extract_text(path: str) -> str:
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        reader = PdfReader(p)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if ext == ".docx":
        doc = Document(p)
        return "\n".join(para.text for para in doc.paragraphs)
    if ext == ".txt":
        return p.read_text()
    raise ValueError(f"Unsupported file type: {ext}")


if __name__ == "__main__":
    print(extract_text(sys.argv[1]))
