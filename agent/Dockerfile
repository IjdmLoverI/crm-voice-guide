FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# libatomic1: Playwright's bundled Node needs it and the slim image does not ship it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 appuser
COPY . .
USER appuser
CMD ["python", "main.py", "start"]
