FROM python:3.12-slim
WORKDIR /workspace
COPY apps/api/requirements.txt /tmp/requirements.txt
COPY apps/api/requirements.lock /tmp/requirements.lock
COPY marketplace-sales /workspace/marketplace-sales
RUN pip install --no-cache-dir -r /tmp/requirements.txt -c /tmp/requirements.lock
COPY apps /workspace/apps
COPY prompts /workspace/prompts
COPY assets /workspace/assets
COPY alembic.ini /workspace/alembic.ini
USER 10001
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8765", "--no-proxy-headers", "--no-access-log"]
