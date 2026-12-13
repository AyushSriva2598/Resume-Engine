"""Utility helpers for the Parser service."""

import hashlib
from typing import List


def generate_resume_id(s3_key: str) -> str:
    """Generate a deterministic, URL-safe ID from the S3 object key.

    Uses SHA-256 truncated to 12 hex chars — collision-safe for <10k resumes
    per hiring drive while keeping DynamoDB partition keys short.
    """
    return hashlib.sha256(s3_key.encode("utf-8")).hexdigest()[:12]


def get_skill_list() -> List[str]:
    """Return a broad list of tech skills for keyword matching.

    Kept lowercase — the matcher in extractors.py normalises input before
    comparison so casing in resumes doesn't matter.
    """
    return [
        # Languages
        "python", "java", "javascript", "typescript", "c++", "c#", "go",
        "rust", "ruby", "php", "swift", "kotlin", "scala", "r", "matlab",
        "perl", "bash", "shell", "sql", "nosql", "graphql",
        # Web / frontend
        "html", "css", "react", "angular", "vue", "next.js", "node.js",
        "express", "django", "flask", "fastapi", "spring", "spring boot",
        # Data & ML
        "pandas", "numpy", "scikit-learn", "tensorflow", "pytorch",
        "keras", "spark", "hadoop", "kafka", "airflow", "dbt",
        "machine learning", "deep learning", "nlp", "computer vision",
        "data science", "data engineering", "data analysis",
        # Cloud & DevOps
        "aws", "azure", "gcp", "docker", "kubernetes", "terraform",
        "ansible", "jenkins", "github actions", "gitlab ci", "circleci",
        "cloudformation", "helm", "argocd",
        # Databases
        "mysql", "postgresql", "mongodb", "redis", "elasticsearch",
        "dynamodb", "cassandra", "sqlite", "oracle", "sql server",
        # Infrastructure & networking
        "linux", "nginx", "apache", "rest", "rest api", "grpc", "microservices",
        "serverless", "lambda", "ecs", "fargate", "ec2", "s3", "sqs",
        "sns", "api gateway", "cloudwatch", "iam",
        # Tools & practices
        "git", "jira", "confluence", "agile", "scrum", "ci/cd",
        "devops", "sre", "monitoring", "logging", "observability",
        "prometheus", "grafana", "datadog",
        # Security
        "oauth", "jwt", "ssl", "tls", "encryption",
        "penetration testing", "soc2", "compliance",
    ]
