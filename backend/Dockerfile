# Pinned Python 3.12 base image
FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Create non-root system user
RUN groupadd --system erp && useradd --system --gid erp --create-home erp

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip==26.3 && \
    pip install --no-cache-dir -r /app/requirements.txt

COPY --chown=erp:erp . /app

USER erp

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "6", "--keep-alive", "5", "--timeout", "60"]
