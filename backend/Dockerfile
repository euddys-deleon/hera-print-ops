FROM python:3.13-slim
WORKDIR /app
RUN useradd --system --uid 10001 hera
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
USER hera
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --no-proxy-headers --host 0.0.0.0 --port 8000"]
