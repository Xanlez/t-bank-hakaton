# Структура проекта для агентов

Этот документ описывает, как должен быть устроен репозиторий, чтобы панель деплоя смогла его запустить на сервере. Копируй правила в `AGENTS.md` / `CLAUDE.md` проекта.

## Жёсткие требования

1. **Запуск только через `docker-compose.prod.yml`** в корне репозитория. Другие compose-файлы не используются.
2. **Не публикуй порты `80` и `443`** внутри проекта. TLS и внешняя маршрутизация — на серверном Caddy. Не запускай собственный Caddy/nginx на `80/443`.
3. Все сервисы, к которым должен ходить внешний трафик, подключаются к **внешней Docker-сети `proxy_net`**:
   ```yaml
   networks:
     proxy:
       external: true
       name: proxy_net
   ```
4. Приложение внутри контейнера слушает **`0.0.0.0:80`** (не `127.0.0.1`). Для внешнего сервиса обязательно задай `container_name: ${PROJECT_CONTAINER_NAME}` — панель передаёт это имя из своего `.env`, и по нему заранее настраивается Caddy.
5. Секреты и настройки — в `.env` в корне (не коммить). Compose читает его автоматически.
6. У каждого долгоживущего сервиса: `restart: unless-stopped`, при возможности `healthcheck`.
7. Используй multi-stage сборку и `.dockerignore`, чтобы образ был маленьким.
8. БД — PostgreSQL. Строка подключения берётся из `DATABASE_URL`. Миграции/создание схемы должны запускаться при старте контейнера.

## Пример `docker-compose.prod.yml`

```yaml
services:
  app:
    build: .
    container_name: ${PROJECT_CONTAINER_NAME}
    restart: unless-stopped
    env_file: .env
    environment:
      DATABASE_URL: ${DATABASE_URL}
    expose:
      - "80"
    networks:
      - proxy
    healthcheck:
      test: ["CMD-SHELL", "wget -qO- http://127.0.0.1:80/health || exit 1"]
      interval: 10s
      timeout: 5s
      retries: 5

networks:
  proxy:
    external: true
    name: proxy_net
```

Панель передаёт `PROJECT_CONTAINER_NAME` в окружение `docker compose`, поэтому подстановка в `container_name` работает автоматически. Серверный Caddy настраивается заранее:

```caddyfile
example.com {
    encode zstd gzip
    reverse_proxy app:80
}
```

где `app` — значение `PROJECT_CONTAINER_NAME` из `.env` панели.

## Переменные окружения

Минимальный `.env`:

```env
DATABASE_URL=postgresql://user:password@db-host:5432/dbname
# добавь свои секреты: JWT_SECRET, API_KEY и т.д.
```

`DATABASE_URL` должна быть доступна из контейнера приложения.

## Dockerfile по языкам

### Node.js

```dockerfile
FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY package*.json ./
RUN npm ci --omit=dev
COPY --from=build /app/dist ./dist
ENV PORT=80
EXPOSE 80
CMD ["node", "dist/index.js"]
```

### Python

```dockerfile
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 80
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "80"]
```

### Go

```dockerfile
FROM golang:1.23-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -o /out/app ./...

FROM alpine:3.20
COPY --from=build /out/app /app
EXPOSE 80
CMD ["/app"]
```

### Java (Maven)

```dockerfile
FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /src
COPY pom.xml ./
RUN mvn -q dependency:go-offline
COPY src ./src
RUN mvn -q package -DskipTests

FROM eclipse-temurin:21-jre
COPY --from=build /src/target/*.jar /app.jar
EXPOSE 80
CMD ["java", "-jar", "/app.jar"]
```

### .NET

```dockerfile
FROM mcr.microsoft.com/dotnet/sdk:8.0 AS build
WORKDIR /src
COPY . .
RUN dotnet publish -c Release -o /out

FROM mcr.microsoft.com/dotnet/aspnet:8.0
WORKDIR /app
COPY --from=build /out .
ENV ASPNETCORE_URLS=http://+:80
EXPOSE 80
CMD ["dotnet", "MyApp.dll"]
```

### PHP

```dockerfile
FROM php:8.3-fpm-alpine
WORKDIR /var/www/html
COPY . .
RUN docker-php-ext-install pdo pdo_pgsql
EXPOSE 9000
```

Для PHP обычно добавляют сервис nginx внутри compose. Именно nginx должен слушать `0.0.0.0:80` и иметь `container_name: ${PROJECT_CONTAINER_NAME}`; php-fpm остаётся внутренним сервисом.

### Статический сайт (React/Vue/Svelte)

```dockerfile
FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
```

`nginx.conf` должен слушать `80`.

## Чек-лист перед деплоем

- [ ] `docker-compose.prod.yml` лежит в корне.
- [ ] Сервисы с внешним трафиком подключены к `proxy_net`.
- [ ] Нет публикации `80/443`, нет своего TLS.
- [ ] Приложение слушает `0.0.0.0:80`.
- [ ] Внешний сервис имеет `container_name: ${PROJECT_CONTAINER_NAME}`.
- [ ] `.env` содержит `DATABASE_URL` и нужные секреты.
- [ ] Есть `restart: unless-stopped` и healthcheck.
