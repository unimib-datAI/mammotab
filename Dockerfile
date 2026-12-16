FROM python:3.12-slim-bookworm AS dependencies

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

FROM dependencies AS llm-dependencies

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential cmake ninja-build \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-llm.txt .
RUN CMAKE_BUILD_PARALLEL_LEVEL=2 \
    CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DLLAMA_CURL=OFF" \
    python -m pip install --no-cache-dir -r requirements-llm.txt

FROM python:3.12-slim-bookworm AS application

ENV PATH="/opt/venv/bin:$PATH" \
    HOME=/tmp \
    PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY mammotab*.py mammostats.py check_duplicates.py merge_title_dicts.py parallel_*.sh LICENSE ./
COPY utilities ./utilities
COPY corrections/enwiki_20261101_*conflicts.txt ./corrections/
COPY tests ./tests

RUN install -d -o 10001 -g 10001 /work
WORKDIR /work
USER 10001:10001

ENTRYPOINT ["python", "/app/mammotab.py"]
CMD ["--help"]

FROM application AS slim

COPY --from=dependencies /opt/venv /opt/venv

FROM application AS full

COPY --from=llm-dependencies /opt/venv /opt/venv
RUN python -c "from llama_cpp import Llama, LlamaGrammar"
