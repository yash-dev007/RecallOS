FROM python:3.13-slim

WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN pip install --no-cache-dir "fastapi" "uvicorn[standard]" "sqlalchemy" "pydantic" "httpx" "PyMuPDF" "python-multipart" "psycopg[binary]"

COPY app ./app
COPY migrations ./migrations

ENV STORAGE_DIR=/data/books
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
