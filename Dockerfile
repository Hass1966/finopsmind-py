# Stage 1: build the React UI
FROM node:22-slim AS ui
WORKDIR /ui
COPY ui/package*.json ./
RUN npm ci
COPY ui ./
RUN npm run build

# Stage 2: Python runtime serving the API, the agents and the built UI
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[postgres,aws,azure]"
COPY --from=ui /ui/dist ./ui/dist
USER 1000
# One image, several roles: set the command per ECS task / Container App.
#   finopsmind-api, or any MCP module with --http: finopsmind-{cost,salesforce,oracle,sap,appmod,remediation}-mcp
EXPOSE 8080 8000
CMD ["finopsmind-api"]
