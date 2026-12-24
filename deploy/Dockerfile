# Single container: FastAPI on 127.0.0.1:8000 (internal only), Streamlit on
# $PORT (the public port; Render sets it, 7860 is the Hugging Face default).
# Build from the repository root: docker build -f deploy/Dockerfile .
FROM python:3.11-slim

# Arabic-capable font for the payroll PDF.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2 \
    FASTEMBED_CACHE_PATH=/home/user/.cache/fastembed \
    API_BASE_URL=http://127.0.0.1:8000 \
    SHOW_DEMO_LOGINS=1
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

COPY --chown=user . .

# Bake in the embedding model and the policy vectors, so a cold start neither
# downloads the model nor embeds every document.
RUN python -m app.rag.ingest --precompute && python -m compileall -q app
ENV HF_HUB_OFFLINE=1

EXPOSE 7860
CMD ["sh", "deploy/start.sh"]
