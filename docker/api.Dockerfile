FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock requirements-langfuse.lock .
RUN pip install --no-cache-dir -c requirements.lock -r requirements-langfuse.lock fastapi uvicorn langgraph httpx pyjwt cryptography \
    && groupadd -g 10001 merchant && useradd -r -u 10001 -g merchant merchant
COPY merchant_mvp ./merchant_mvp
COPY data ./data
COPY scripts/membership/reconcile.py scripts/membership/log_identity.py ./scripts/membership/
RUN mkdir -m 700 /app/.merchant-state && chown merchant:merchant /app/.merchant-state
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","merchant_mvp.api:app","--host","0.0.0.0","--port","8000"]
