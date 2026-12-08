FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[postgres,aws,azure]"
USER 1000
# One image, several roles: set the command per ECS task / Container App.
#   finopsmind-api | finopsmind-cost-mcp --http | finopsmind-crm-mcp --http | finopsmind-appmod-mcp --http
EXPOSE 8080 8000
CMD ["finopsmind-api"]
