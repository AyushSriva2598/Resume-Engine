"""Unit tests for scoring logic."""

import os

# Set dummy region before importing scoring module (it creates boto3 resource at import time)
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")

from lib.scoring import (  # noqa: E402
    match_skills,
    calculate_score,
    get_recommendation,
    score_resume,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

DEFAULT_JD = {
    "jd_id": "default",
    "required_skills": ["python", "aws", "docker", "sql", "git", "linux", "rest api", "ci/cd"],
    "preferred_skills": ["kubernetes", "terraform", "redis", "graphql",
                         "typescript", "react", "kafka", "elasticsearch"],
    "weights": {"required": 70, "preferred": 30},
}

PERFECT_CANDIDATE = {
    "resume_id": "perfect",
    "candidate_name": "Perfect Pete",
    "email": "pete@example.com",
    "phone": "555-0001",
    "skills": ["python", "aws", "docker", "sql", "git", "linux", "rest api", "ci/cd",
               "kubernetes", "terraform", "redis", "graphql",
               "typescript", "react", "kafka", "elasticsearch"],
}

PARTIAL_CANDIDATE = {
    "resume_id": "partial",
    "candidate_name": "Partial Pat",
    "email": "pat@example.com",
    "phone": "555-0002",
    "skills": ["python", "aws", "docker", "git"],
}

EMPTY_CANDIDATE = {
    "resume_id": "empty",
    "candidate_name": "Empty Ed",
    "email": "ed@example.com",
    "phone": "555-0003",
    "skills": [],
}


# ---------------------------------------------------------------------------
# match_skills
# ---------------------------------------------------------------------------

class TestMatchSkills:
    def test_full_match(self):
        matched, missing = match_skills(
            ["python", "aws", "docker"],
            ["python", "aws", "docker"],
        )
        assert matched == ["python", "aws", "docker"]
        assert missing == []

    def test_partial_match(self):
        matched, missing = match_skills(
            ["python", "java"],
            ["python", "aws", "docker"],
        )
        assert matched == ["python"]
        assert set(missing) == {"aws", "docker"}

    def test_case_insensitive(self):
        matched, missing = match_skills(["Python", "AWS"], ["python", "aws"])
        assert len(matched) == 2
        assert missing == []

    def test_no_match(self):
        matched, missing = match_skills(["java", "spring"], ["python", "aws"])
        assert matched == []
        assert set(missing) == {"python", "aws"}

    def test_empty_candidate(self):
        matched, missing = match_skills([], ["python", "aws"])
        assert matched == []
        assert len(missing) == 2


# ---------------------------------------------------------------------------
# calculate_score
# ---------------------------------------------------------------------------

class TestCalculateScore:
    def test_perfect_score(self):
        score = calculate_score(
            matched_required=["a", "b", "c"],
            total_required=["a", "b", "c"],
            matched_preferred=["x", "y"],
            total_preferred=["x", "y"],
            weights={"required": 70, "preferred": 30},
        )
        assert score == 100.0

    def test_zero_score(self):
        score = calculate_score(
            matched_required=[],
            total_required=["a", "b"],
            matched_preferred=[],
            total_preferred=["x", "y"],
            weights={"required": 70, "preferred": 30},
        )
        assert score == 0.0

    def test_only_required(self):
        score = calculate_score(
            matched_required=["a", "b"],
            total_required=["a", "b"],
            matched_preferred=[],
            total_preferred=["x", "y"],
            weights={"required": 70, "preferred": 30},
        )
        assert score == 70.0

    def test_empty_lists(self):
        score = calculate_score([], [], [], [], {"required": 70, "preferred": 30})
        assert score == 0.0


# ---------------------------------------------------------------------------
# get_recommendation
# ---------------------------------------------------------------------------

class TestGetRecommendation:
    def test_strong(self):
        assert get_recommendation(85) == "Strong Match"

    def test_potential(self):
        assert get_recommendation(55) == "Potential Match"

    def test_weak(self):
        assert get_recommendation(20) == "Weak Match"

    def test_boundary_70(self):
        assert get_recommendation(70) == "Strong Match"

    def test_boundary_40(self):
        assert get_recommendation(40) == "Potential Match"


# ---------------------------------------------------------------------------
# score_resume (integration)
# ---------------------------------------------------------------------------

class TestScoreResume:
    def test_perfect_candidate(self):
        result = score_resume(PERFECT_CANDIDATE, DEFAULT_JD)
        assert result["score"] == 100.0
        assert result["recommendation"] == "Strong Match"
        assert result["missing_required"] == []
        assert result["missing_preferred"] == []

    def test_partial_candidate(self):
        result = score_resume(PARTIAL_CANDIDATE, DEFAULT_JD)
        assert 0 < result["score"] < 100
        assert len(result["missing_required"]) > 0
        assert result["resume_id"] == "partial"

    def test_empty_candidate(self):
        result = score_resume(EMPTY_CANDIDATE, DEFAULT_JD)
        assert result["score"] == 0.0
        assert result["recommendation"] == "Weak Match"
        assert len(result["missing_required"]) == len(DEFAULT_JD["required_skills"])

    def test_result_has_all_fields(self):
        result = score_resume(PARTIAL_CANDIDATE, DEFAULT_JD)
        expected_keys = {
            "resume_id", "candidate_name", "email", "phone", "score",
            "matched_required", "matched_preferred",
            "missing_required", "missing_preferred",
            "recommendation", "jd_id",
        }
        assert expected_keys.issubset(result.keys())


# ---------------------------------------------------------------------------
# Job description cache: editing the JD in DynamoDB must reach running tasks
# ---------------------------------------------------------------------------

def test_jd_cache_expires_so_jd_swap_needs_no_redeploy(monkeypatch):
    from lib import scoring

    calls = {"n": 0}

    class FakeTable:
        def get_item(self, Key):
            calls["n"] += 1
            return {"Item": {"jd_id": Key["jd_id"], "required_skills": [f"skill{calls['n']}"],
                             "preferred_skills": [], "weights": {"required": 70, "preferred": 30}}}

    class FakeDynamo:
        def Table(self, _name):
            return FakeTable()

    monkeypatch.setattr(scoring, "_dynamodb", FakeDynamo())
    scoring._jd_cache.clear()
    monkeypatch.setattr(scoring, "JD_CACHE_TTL", 30)

    first = scoring.load_job_description("jd-table", "default")
    again = scoring.load_job_description("jd-table", "default")
    assert first is again and calls["n"] == 1          # served from cache

    monkeypatch.setattr(scoring, "JD_CACHE_TTL", 0)    # simulate TTL elapsed
    swapped = scoring.load_job_description("jd-table", "default")
    assert calls["n"] == 2
    assert swapped["required_skills"] == ["skill2"]    # new JD picked up
