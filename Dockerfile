FROM node:24-alpine AS web
WORKDIR /app
ARG VITE_STUDENT_API=legacy
ENV VITE_STUDENT_API=$VITE_STUDENT_API
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ frontend/
COPY experiments/cases.csv experiments/results-template.csv experiments/
COPY tsconfig.json ./
RUN npm run typecheck && npm run build

FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY --from=web /app/dist ./dist
COPY backend/ backend/
COPY data/ data/
COPY tests/ tests/
COPY experiments/ experiments/
RUN mkdir -p docs
EXPOSE 8000
CMD ["python","-m","uvicorn","backend.main:app","--host","0.0.0.0","--port","8000"]
