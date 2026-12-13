"""Unit tests for resume extraction functions."""

import pytest

from lib.extractors import (
    extract_email,
    extract_name,
    extract_phone,
    extract_skills,
    extract_education,
    extract_experience,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SAMPLE_RESUME = """John Doe
john.doe@example.com | (555) 123-4567

Summary
Experienced software engineer with 5 years in cloud development.

Skills
Python, AWS, Docker, Kubernetes, SQL, Git, Linux, REST API, CI/CD

Experience
Senior Software Engineer — Acme Corp
Jan 2021 – Present
Led migration of monolithic app to microservices on ECS Fargate.

Software Engineer — Beta Inc
Jun 2018 – Dec 2020
Built data pipelines using Python and AWS Lambda.

Education
B.Tech in Computer Science — State University, 2018
AWS Solutions Architect Associate — 2022
"""


MINIMAL_RESUME = """Jane Smith
jsmith@mail.com
9876543210

Skills
python
"""


# ---------------------------------------------------------------------------
# extract_name
# ---------------------------------------------------------------------------

class TestExtractName:
    def test_basic(self):
        assert extract_name(SAMPLE_RESUME) == "John Doe"

    def test_minimal(self):
        assert extract_name(MINIMAL_RESUME) == "Jane Smith"

    def test_empty(self):
        assert extract_name("") == "Unknown"

    def test_blank_lines(self):
        assert extract_name("\n\n\nAlice\n") == "Alice"

    def test_header_line_skipped(self):
        text = "Education\nBob Jones\nbob@test.com"
        assert extract_name(text) == "Bob Jones"


# ---------------------------------------------------------------------------
# extract_email
# ---------------------------------------------------------------------------

class TestExtractEmail:
    def test_basic(self):
        assert extract_email(SAMPLE_RESUME) == "john.doe@example.com"

    def test_plus_address(self):
        assert extract_email("user+tag@gmail.com") == "user+tag@gmail.com"

    def test_none(self):
        assert extract_email("no email here") is None


# ---------------------------------------------------------------------------
# extract_phone
# ---------------------------------------------------------------------------

class TestExtractPhone:
    def test_parenthesized(self):
        result = extract_phone("Call (555) 123-4567 now")
        assert result is not None
        assert "555" in result

    def test_dashed(self):
        result = extract_phone("Phone: 123-456-7890")
        assert result is not None

    def test_none(self):
        assert extract_phone("no phone") is None


# ---------------------------------------------------------------------------
# extract_skills
# ---------------------------------------------------------------------------

class TestExtractSkills:
    def test_matching(self):
        skills = ["python", "aws", "docker", "java"]
        matched = extract_skills(SAMPLE_RESUME, skills)
        assert "python" in matched
        assert "aws" in matched
        assert "docker" in matched
        assert "java" not in matched

    def test_case_insensitive(self):
        matched = extract_skills("I know Python and AWS", ["python", "aws"])
        assert "python" in matched
        assert "aws" in matched

    def test_empty_skill_list(self):
        assert extract_skills(SAMPLE_RESUME, []) == []

    def test_no_matches(self):
        assert extract_skills("nothing relevant", ["python", "aws"]) == []

    def test_word_boundary(self):
        # 'go' should not match 'google'
        matched = extract_skills("I work at Google", ["go"])
        assert "go" not in matched


# ---------------------------------------------------------------------------
# extract_education
# ---------------------------------------------------------------------------

class TestExtractEducation:
    def test_basic(self):
        edu = extract_education(SAMPLE_RESUME)
        assert len(edu) >= 1
        assert any("B.Tech" in line for line in edu)

    def test_missing_section(self):
        assert extract_education("No education section here") == []


# ---------------------------------------------------------------------------
# extract_experience
# ---------------------------------------------------------------------------

class TestExtractExperience:
    def test_basic(self):
        exp = extract_experience(SAMPLE_RESUME)
        assert len(exp) >= 1
        assert any("Acme" in line for line in exp)

    def test_missing_section(self):
        assert extract_experience("No experience section here") == []


# ---------------------------------------------------------------------------
# Demo-critical behaviour
# ---------------------------------------------------------------------------

def test_default_jd_skills_are_all_extractable():
    """Every skill in the seeded default JD must exist in the parser's skill list,
    otherwise a candidate can never match it (e.g. 'rest api')."""
    from lib.utils import get_skill_list
    skills = set(get_skill_list())
    jd = ["python", "aws", "docker", "sql", "git", "linux", "rest api", "ci/cd",
          "kubernetes", "terraform", "redis", "graphql", "typescript", "react",
          "kafka", "elasticsearch"]
    assert [s for s in jd if s not in skills] == []


def test_rest_api_phrase_is_extracted():
    from lib.extractors import extract_skills
    from lib.utils import get_skill_list
    assert "rest api" in extract_skills("Built REST API services in Python", get_skill_list())


def test_corrupted_pdf_raises(tmp_path):
    """Poison-message test: a non-PDF renamed to .pdf must raise (-> retries -> DLQ)."""
    from lib.extractors import extract_text
    bad = tmp_path / "corrupted_resume.pdf"
    bad.write_text("NOT_A_VALID_PDF_FILE_CORRUPTED_DATA_FOR_TESTING")
    with pytest.raises(Exception):
        extract_text(str(bad))


def test_txt_is_unsupported(tmp_path):
    from lib.extractors import extract_text
    f = tmp_path / "resume.txt"
    f.write_text("Jane Doe")
    with pytest.raises(ValueError):
        extract_text(str(f))
