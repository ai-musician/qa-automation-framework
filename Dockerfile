# Two images from one file:
#   api    the mock fintech API: REST (Flask) and gRPC, and the Postgres driver
#   tests  pytest + Playwright with the browsers already installed
# Built and run together by docker-compose.yml.

FROM python:3.12-slim AS api
WORKDIR /app
COPY requirements.txt .
# the same versions as the tests use, but only what the API needs
RUN grep -iE '^(flask|psycopg|psycopg-pool|grpcio|protobuf)[=\[]' requirements.txt | xargs pip install --no-cache-dir
COPY mock_server/ mock_server/
COPY grpc_api/ grpc_api/
ENV HOST=0.0.0.0 PORT=5050 GRPC_PORT=50052
EXPOSE 5050 50052
# not root: the same UID as the Helm chart (charts/mock-payments), and a number so that Kubernetes' runAsNonRoot can verify it
USER 10001:10001
HEALTHCHECK --interval=2s --timeout=2s --retries=15 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5050/')"
CMD ["python", "-m", "mock_server.app"]


# Microsoft's Playwright image: the same version as in requirements.txt, so its browsers match
FROM mcr.microsoft.com/playwright/python:v1.56.0-noble AS tests
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# the API runs in its own container, so the tests don't start one
ENV START_MOCK_SERVER=false
# -n auto: run the tests in parallel, one worker per CPU core (pytest-xdist; load tests stay in one process)
CMD ["pytest", "-n", "auto"]
