"""Resume text extraction and field parsing.

Supports PDF (.pdf) and Word (.docx) files.  Every public function is
pure (no I/O beyond reading the file handed to it) so the module is
straightforward to unit-test.
"""

import os
import re
from typing import Dict, List, Optional

import docx  # python-docx
from PyPDF2 import PdfReader


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------

def extract_text(file_path: str) -> str:
    """Read raw text from a PDF or DOCX file.

    Raises ValueError for unsupported extensions so the caller can route
    the message to the DLQ instead of retrying forever.
    """
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        return _extract_pdf(file_path)
    elif ext == ".docx":
        return _extract_docx(file_path)
    else:
        raise ValueError(f"Unsupported file type: {ext}")


def _extract_pdf(path: str) -> str:
    reader = PdfReader(path)
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages)


def _extract_docx(path: str) -> str:
    doc = docx.Document(path)
    return "\n".join(para.text for para in doc.paragraphs)


# ---------------------------------------------------------------------------
# Field extraction
# ---------------------------------------------------------------------------

# Common section headers (case-insensitive match)
_SECTION_HEADERS = re.compile(
    r"^(?:education|experience|work\s*experience|employment|projects|"
    r"skills|certifications?|summary|objective|awards|publications|"
    r"interests|languages|references)\s*:?\s*$",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

# Handles: +91-9876543210, (123) 456-7890, 123-456-7890, +1 234 567 8901
_PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[\s\-]?)?"          # optional country code
    r"(?:\(?\d{2,5}\)?[\s\-]?)?"        # optional area code
    r"\d{3,5}[\s\-]?\d{3,5}"           # core number
)


def extract_name(text: str) -> str:
    """Heuristic: the first non-empty, non-header line is usually the name.

    Falls back to 'Unknown' so downstream scoring still works.
    """
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Skip lines that look like section headers or contact info
        if _SECTION_HEADERS.match(line):
            continue
        if _EMAIL_RE.search(line) or _PHONE_RE.search(line):
            continue
        # Likely the candidate's name
        return line
    return "Unknown"


def extract_email(text: str) -> Optional[str]:
    """Return the first email address found, or None."""
    match = _EMAIL_RE.search(text)
    return match.group(0) if match else None


def extract_phone(text: str) -> Optional[str]:
    """Return the first phone number found, or None."""
    match = _PHONE_RE.search(text)
    return match.group(0).strip() if match else None


def extract_skills(text: str, skill_list: List[str]) -> List[str]:
    """Case-insensitive keyword matching against the provided skill list.

    Uses word-boundary matching so 'go' won't match 'google' and 'r'
    won't match every word containing the letter r.
    """
    text_lower = text.lower()
    matched: List[str] = []
    for skill in skill_list:
        # Escape regex-special chars in skill names (e.g. 'c++', 'c#')
        pattern = r"\b" + re.escape(skill) + r"\b"
        if re.search(pattern, text_lower):
            matched.append(skill)
    return sorted(set(matched))


def _extract_section(text: str, header_pattern: str) -> List[str]:
    """Pull lines from under a section header until the next header.

    Returns an empty list when the section isn't found.
    """
    lines = text.splitlines()
    capture = False
    result: List[str] = []

    header_re = re.compile(header_pattern, re.IGNORECASE)

    for line in lines:
        stripped = line.strip()
        if header_re.match(stripped):
            capture = True
            continue
        if capture:
            # Stop at the next section header
            if _SECTION_HEADERS.match(stripped):
                break
            if stripped:
                result.append(stripped)

    return result


def extract_education(text: str) -> List[str]:
    """Lines under the 'Education' section."""
    return _extract_section(text, r"^education\s*:?\s*$")


def extract_experience(text: str) -> List[str]:
    """Lines under 'Experience' or 'Work Experience' sections."""
    return _extract_section(
        text, r"^(?:experience|work\s*experience|employment)\s*:?\s*$"
    )


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def parse_resume(file_path: str, skill_list: List[str]) -> Dict:
    """Parse a single resume file into a structured dict.

    This is the only function the main app.py calls — it bundles every
    extraction step and returns a flat, JSON-serialisable dict.
    """
    text = extract_text(file_path)

    return {
        "candidate_name": extract_name(text),
        "email": extract_email(text),
        "phone": extract_phone(text),
        "skills": extract_skills(text, skill_list),
        "education": extract_education(text),
        "experience": extract_experience(text),
        "raw_text_length": len(text),
    }
