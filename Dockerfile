# Training Assistant — backend + UI in one container
FROM python:3.13-slim

WORKDIR /app

# Install dependencies first (better layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application
COPY . .

EXPOSE 8000

# On startup: build both databases from the data, then serve the app + UI.
CMD ["sh", "-c", "python -m src.etl.run_etl && uvicorn src.api.main:app --host 0.0.0.0 --port 8000"]
