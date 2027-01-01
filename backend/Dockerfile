FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./
COPY routers ./routers

# Not root: a fault in the app then stays inside its own data folder.
RUN useradd --uid 1000 --create-home app && mkdir -p /app/data && chown app /app/data
USER app

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
