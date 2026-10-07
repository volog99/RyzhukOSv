"""Estrae testo da file di ogni tipo, con dipendenze opzionali.

PDF, DOCX e OCR (immagini) si appoggiano a librerie che si caricano solo
quando servono: senza di esse, i file di testo si leggono comunque, e per gli
altri il messaggio dice esattamente cosa installare. Niente qui e' importato
all'avvio se non la libreria standard.
"""

from __future__ import annotations

import html as _html_lib
import importlib.util
import re
from pathlib import Path

import httpx

TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".py",
    ".json",
    ".csv",
    ".log",
    ".html",
    ".htm",
    ".css",
    ".js",
    ".ts",
    ".yaml",
    ".yml",
    ".xml",
    ".toml",
    ".ini",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}


def _read_text(path: Path) -> str:
    for encoding in ("utf-8", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def _parse_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("manca pypdf: pip install pypdf") from error
    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _parse_docx(path: Path) -> str:
    try:
        import docx
    except ImportError as error:
        raise RuntimeError("manca python-docx: pip install python-docx") from error
    document = docx.Document(str(path))
    return "\n".join(p.text for p in document.paragraphs)


def _parse_image(path: Path) -> str:
    try:
        import pytesseract
        from PIL import Image
    except ImportError as error:
        raise RuntimeError(
            "manca pytesseract e Pillow: pip install pytesseract pillow"
        ) from error
    return pytesseract.image_to_string(Image.open(path))


def parse_file(path) -> str:
    """Il testo di un file, qualunque sia il formato (se il parser c'e')."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    suffix = p.suffix.lower()
    if suffix in TEXT_EXTENSIONS or suffix == "":
        return _read_text(p)
    if suffix == ".pdf":
        return _parse_pdf(p)
    if suffix == ".docx":
        return _parse_docx(p)
    if suffix in IMAGE_EXTENSIONS:
        return _parse_image(p)
    # Estensione sconosciuta: prova come testo, poi arrenditi con un motivo.
    try:
        return _read_text(p)
    except Exception as error:
        raise ValueError(f"formato non supportato: {
                suffix or 'senza estensione'}") from error


def capabilities() -> dict:
    """Quali parser sono davvero disponibili su questa macchina."""

    def has(module: str) -> bool:
        return importlib.util.find_spec(module) is not None

    return {
        "pdf": has("pypdf"),
        "docx": has("docx"),
        "ocr": has("pytesseract") and has("PIL"),
    }


def strip_html(text: str) -> str:
    """Toglie i tag e le entita' da una pagina, lasciando il testo leggibile."""
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text or "")
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = _html_lib.unescape(text)
    return re.sub(r"[ \t]+", " ", text)


def fetch_text(url: str, timeout: float = 20.0) -> str:
    """Scarica una pagina e ne estrae il testo, HTML o puro che sia."""
    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    content_type = (response.headers.get("content-type") or "").lower()
    if "html" in content_type or "<" in response.text[:500]:
        return strip_html(response.text)
    return response.text
