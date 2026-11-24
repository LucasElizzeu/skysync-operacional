FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM postgres:17-bookworm AS pgtools
RUN mkdir -p /pgtools/lib && cp /usr/lib/postgresql/17/bin/pg_dump /usr/lib/postgresql/17/bin/pg_restore /pgtools/ && \
    ldd /pgtools/pg_dump /pgtools/pg_restore | awk '/=> \// {print $3}' | sort -u | \
    xargs -r cp -Lt /pgtools/lib/ && /pgtools/pg_restore --version

FROM python:3.12-slim-bookworm
COPY --from=pgtools /pgtools /pgtools
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ ./backend/
COPY benchmark.py ./
COPY --from=frontend /build/dist ./web/dist
EXPOSE 8000
CMD ["python", "-m", "backend.transferir"]

