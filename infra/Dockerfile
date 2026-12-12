# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS build
WORKDIR /build
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
RUN pip install --no-cache-dir --upgrade pip \
 && pip wheel --no-cache-dir --wheel-dir /wheels ".[postgres,langfuse]"

FROM python:3.12-slim
# RUN_AS=root only for hosts that mount a root-owned volume (Fly.io): the entrypoint then
# fixes the volume's owner and drops to uid 10001 before the app starts.
ARG RUN_AS=medguard
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
# pick up Debian security fixes released after the base image was built
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 medguard
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels
COPY --chmod=755 infra/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
USER ${RUN_AS}
WORKDIR /home/medguard
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/health')"
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["sh", "-c", "uvicorn --factory medguard.api.app:create_app --host 0.0.0.0 --port ${PORT} --proxy-headers --no-server-header"]
