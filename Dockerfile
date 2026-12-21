FROM node:22-alpine AS web
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY data data
COPY --from=web /app/frontend/dist frontend/dist
ENV PORT=8000
CMD ["sh","-c","export MCP_URL=http://127.0.0.1:$PORT/mcp; exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT"]
