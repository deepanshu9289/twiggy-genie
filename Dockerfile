FROM python:3.10-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN groupadd -g 10001 twiggy && useradd -u 10001 -g twiggy -m twiggy && mkdir /app/storage && chown twiggy:twiggy /app/storage
COPY app/ ./app/
COPY frontend/ ./frontend/
COPY data/*.json ./data/
COPY data/*.csv ./data/
COPY seed_database.py deployment_start.py railway_entrypoint.py ./
USER twiggy
ENV TWIGGY_DB_PATH=/app/storage/twiggy.db
EXPOSE 8000
CMD ["python","railway_entrypoint.py"]
