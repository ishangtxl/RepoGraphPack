FROM python:3.12-slim-bookworm

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    git \
    curl \
    libfreetype6-dev \
    libpng-dev \
    nodejs \
    npm \
    pkg-config \
    python3.11 \
    python3.11-dev \
    python3.11-venv \
    && rm -rf /var/lib/apt/lists/*

# Copy project files
COPY pyproject.toml ./
COPY src/ ./src/
COPY manifests/ ./manifests/
COPY model-catalogs/ ./model-catalogs/

# Install Python dependencies
RUN pip install --no-cache-dir -e ".[dev,bench]" && \
    pip install --no-cache-dir openai httpx

# Install Codex CLI for GPT-5.5 repair/Pass@1 runs. Pin to the
# repair100 runtime version so follow-up experiments are comparable.
RUN npm install -g @openai/codex@0.128.0 && \
    codex --version

# Set environment
ENV PYTHONPATH=/app/src
ENV RGP_REPO_CACHE_DIR=/repo-cache

# Entry point script
COPY scripts/container_entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
