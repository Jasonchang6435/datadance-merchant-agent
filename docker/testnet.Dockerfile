FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock .
RUN pip install --no-cache-dir -c requirements.lock eth-account python-dotenv \
    && groupadd -g 10001 merchant && useradd -r -u 10001 -g merchant merchant
COPY merchant_mvp ./merchant_mvp
USER 10001:10001
ENTRYPOINT ["python","-m","merchant_mvp.testnet"]
CMD ["simulate-wallets"]
