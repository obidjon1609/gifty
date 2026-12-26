FROM python:3.12-slim
WORKDIR /srv/gifty
ENV APP_ENV=production PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home gifty && mkdir data && chown gifty:gifty data
COPY --chown=gifty:gifty app app
USER gifty
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers --no-access-log"]
