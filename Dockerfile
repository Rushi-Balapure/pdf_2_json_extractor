# Multi-stage build for the pdf_2_json_extractor command
FROM python:3.11-slim AS builder

WORKDIR /app
COPY . .
RUN pip install --no-cache-dir build && python -m build --wheel

FROM python:3.11-slim

# Tesseract reads scanned pages. Add packages such as tesseract-ocr-fra for more languages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /app/dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm /tmp/*.whl

RUN useradd --create-home app
USER app
WORKDIR /home/app
ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["pdf_2_json_extractor"]
