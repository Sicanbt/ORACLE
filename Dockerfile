FROM python:3.11-slim AS builder
WORKDIR /app
COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.11-slim
WORKDIR /app
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY . .
RUN pip install -e . --no-deps
EXPOSE 8000
CMD ["oracle", "serve", "--host", "0.0.0.0", "--port", "8000"]
