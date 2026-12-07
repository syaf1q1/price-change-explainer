"""Checks applied to every input file before it is opened.

The tool only reads files from folders the user chose. Each file must have an allowed
extension, a sane size and (for .xlsx) a sane uncompressed size, so a renamed or
malicious file is skipped with a clear message instead of crashing the run.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ALLOWED_EXT = {".csv", ".txt", ".xlsx"}
MAX_FILE_BYTES = 10 * 1024 * 1024          # 10 MB on disk
MAX_XLSX_UNPACKED = 60 * 1024 * 1024        # 60 MB unpacked (zip-bomb guard)
MAX_FILES_PER_FOLDER = 2000


class UnsafeFile(Exception):
    """Raised when a file fails a safety check. The message is shown to the user."""


def check_file(path: Path) -> None:
    if path.is_symlink():
        raise UnsafeFile(f"{path.name}: links are not followed")
    ext = path.suffix.lower()
    if ext not in ALLOWED_EXT:
        raise UnsafeFile(f"{path.name}: file type {ext or '(none)'} is not accepted")
    size = path.stat().st_size
    if size == 0:
        raise UnsafeFile(f"{path.name}: file is empty")
    if size > MAX_FILE_BYTES:
        raise UnsafeFile(f"{path.name}: file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB")
    if ext == ".xlsx":
        if not zipfile.is_zipfile(path):
            raise UnsafeFile(f"{path.name}: not a valid Excel workbook")
        with zipfile.ZipFile(path) as zf:
            unpacked = sum(i.file_size for i in zf.infolist())
            if unpacked > MAX_XLSX_UNPACKED:
                raise UnsafeFile(f"{path.name}: workbook unpacks to more than "
                                 f"{MAX_XLSX_UNPACKED // 1024 // 1024} MB")
            if any(n.lower().endswith("vbaproject.bin") for n in zf.namelist()):
                raise UnsafeFile(f"{path.name}: workbook contains macros")


def list_files(folder: Path, pattern: str) -> list[Path]:
    files = sorted(p for p in folder.glob(pattern) if p.is_file() and not p.name.startswith("~$"))
    if len(files) > MAX_FILES_PER_FOLDER:
        raise UnsafeFile(f"{folder}: more than {MAX_FILES_PER_FOLDER} files")
    return files


def read_text(path: Path) -> list[str]:
    """Read a SAP text export. SAP writes Windows-1252 or UTF-8; try both."""
    check_file(path)
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc).splitlines()
        except UnicodeDecodeError:
            continue
    raise UnsafeFile(f"{path.name}: cannot decode text")
