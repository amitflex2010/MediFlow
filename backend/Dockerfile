FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# production runs as this user; the folders are created here so new volumes belong to it
RUN useradd --system --uid 10001 app && mkdir -p /data/uploads /state && chown app /data/uploads /state
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"]
