# Hugging Face Docker Space: public MedGuard demo.
# Spaces run the container as UID 1000 and route traffic to port 7860.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=7860 \
    DATABASE_URL=sqlite:////tmp/medguard.db MEDGUARD_DEMO=1 MEDGUARD_API_KEYS={} LOG_LEVEL=INFO
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 user
WORKDIR /home/user/app
COPY --chown=user pyproject.toml README.md LICENSE NOTICE ./
COPY --chown=user src ./src
RUN pip install --no-cache-dir .
USER user
EXPOSE 7860
CMD ["sh", "-c", "uvicorn --factory medguard.api.app:create_app --host 0.0.0.0 --port ${PORT} --proxy-headers --no-server-header"]
