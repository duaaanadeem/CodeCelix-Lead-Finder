# Inspector Dockerfile: Playwright browser, non-root user, resource-limited, downloads disabled
FROM mcr.microsoft.com/playwright/python:v1.50.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_HEADLESS=true \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app

RUN pip install --no-cache-dir --break-system-packages . \
    && python -m playwright install chromium \
    && useradd --create-home --uid 1001 --shell /bin/bash inspector \
    && mkdir -p /app/.evidence \
    && chown -R inspector:inspector /app \
    && chmod -R a+rX /ms-playwright

USER inspector

CMD ["python", "-m", "arq", "app.workers.inspector_worker.WorkerSettings"]
