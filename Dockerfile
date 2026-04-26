FROM python:3.11-slim

LABEL maintainer="Analysis Agent"
LABEL description="AI-powered GitLab repository analysis agent"

WORKDIR /app

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY . .

# Entry point
CMD ["python", "run.py"]
