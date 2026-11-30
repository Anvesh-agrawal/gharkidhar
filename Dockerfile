# GharKidhar — one container: FastAPI API + the web pages.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
COPY .env.example ./
# No keys are baked in. Without keys the app still starts: it stores data in ./data,
# reads rider sentences with offline rules, and shows "not set up" for voice features.
EXPOSE 3000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3000"]
