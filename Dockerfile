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

FROM python:3.12-slim AS parser
WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV PARSER_DATA_DIR=/var/lib/tfuture-parser
COPY --from=parser-dependencies /opt/venv /opt/venv
COPY backend/__init__.py backend/config.py ./backend/
COPY backend/db ./backend/db
COPY backend/services/__init__.py ./backend/services/
COPY backend/services/assistant.py ./backend/services/
COPY backend/services/parser ./backend/services/parser
COPY backend/services/internships ./backend/services/internships
# Source files can arrive readable only by their owner; the service runs as another user.
RUN chmod -R a+rX /app
RUN install -d -o 10001 -g 10001 /var/lib/tfuture-parser
USER 10001:10001
ENTRYPOINT ["python"]
CMD ["-m", "backend.services.parser.sync", "--skip-scrape"]

FROM python:3.12-slim AS bot
WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencies /opt/venv /opt/venv
COPY backend/__init__.py backend/config.py ./backend/
COPY backend/db ./backend/db
COPY backend/schemas ./backend/schemas
COPY backend/services/__init__.py backend/services/assistant.py backend/services/onboarding.py backend/services/skill_graph.py backend/services/user_context.py ./backend/services/
COPY backend/services/parser/__init__.py backend/services/parser/config.py ./backend/services/parser/
COPY shared ./shared
RUN chmod -R a+rX /app
USER 10001:10001
ENTRYPOINT ["python", "-m", "backend.services.assistant"]

FROM python:3.12-slim AS app
WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencies /opt/venv /opt/venv
COPY backend/*.py ./backend/
COPY backend/api ./backend/api
COPY backend/db ./backend/db
COPY backend/schemas ./backend/schemas
COPY backend/services/*.py ./backend/services/
COPY backend/services/parser/__init__.py backend/services/parser/config.py backend/services/parser/db.py ./backend/services/parser/
COPY backend/services/internships ./backend/services/internships
COPY shared ./shared
COPY --from=frontend /app/frontend/dist ./frontend/dist
# Source files can arrive readable only by their owner; the service runs as another user.
RUN chmod -R a+rX /app
USER 10001:10001
EXPOSE 80
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "80"]

FROM python:3.12-slim AS navigator-worker
WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencies /opt/venv /opt/venv
COPY backend/__init__.py backend/config.py ./backend/
COPY backend/db ./backend/db
COPY backend/schemas ./backend/schemas
COPY backend/services/__init__.py backend/services/catalog_*.py ./backend/services/
COPY backend/services/gosuslugi_parsers ./backend/services/gosuslugi_parsers
USER 10001:10001
CMD ["python", "-m", "backend.services.catalog_worker"]
