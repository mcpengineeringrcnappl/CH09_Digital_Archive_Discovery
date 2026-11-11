FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 app
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY pytest.ini ./pytest.ini
COPY --chown=app:app app ./app
COPY --chown=app:app tests ./tests
USER app
EXPOSE 8001
CMD ["uvicorn", "app.archive_api:app", "--host", "0.0.0.0", "--port", "8001"]