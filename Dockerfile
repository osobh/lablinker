# One container: builds the web app, then runs the API, which also serves it.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm install --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt
COPY api/ api/
COPY ontology/ ontology/
COPY data/ data/
COPY openclaw/ openclaw/
COPY --from=web /web/dist web/dist
RUN python data/generate.py demo_data && python data/generate.py demo_data_tau --profile tau
ENV LAB_DATA_DIR=/data LAB_DEMO_PACE=0.6
VOLUME /data
EXPOSE 8000
WORKDIR /app/api
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
