# BASE_IMAGE lets remote builds use the AWS public mirror (no Docker Hub rate limits)
ARG BASE_IMAGE=python:3.11-slim
FROM ${BASE_IMAGE}

WORKDIR /app

# Install deps first (layer caching — rebuilds only when requirements change)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app.py .
COPY lib/ lib/

# Run as an unprivileged user (security: no root inside the container)
RUN useradd --system --no-create-home app
USER app

# Unbuffered stdout so CloudWatch Logs sees output immediately
CMD ["python", "-u", "app.py"]
