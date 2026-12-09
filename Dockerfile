FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
COPY frontend/public ./public
COPY shared /app/shared
COPY policy_docs /app/policy_docs
RUN npm run build

FROM python:3.12-slim AS dependencies
WORKDIR /app
COPY backend/requirements.txt .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM dependencies AS parser-dependencies
COPY backend/services/parser/requirements.txt parser-requirements.txt
RUN /opt/venv/bin/pip install --no-cache-dir -r parser-requirements.txt

FROM python:3.12-slim
WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV PARSER_DATA_DIR=/var/lib/tfuture-parser
COPY --from=parser-dependencies /opt/venv /opt/venv
COPY backend ./backend
COPY shared ./shared
COPY --from=frontend /app/frontend/dist ./frontend/dist
RUN install -d -o 10001 -g 10001 /var/lib/tfuture-parser
USER 10001:10001
EXPOSE 80
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "80"]
