# Official slim image already includes tzdata and CA certificates.
# One multi-architecture image supports both Home Assistant architectures.
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY app.py feeds.py catalog.py extensions.py market.py logos.py version.py config.yaml ./
COPY web ./web
# Fail the build if a missing dependency or release version would stop startup.
RUN python -c "import ssl; from zoneinfo import ZoneInfo; ZoneInfo('Asia/Jerusalem'); ZoneInfo('America/New_York'); assert ssl.create_default_context().get_ca_certs(); import app; assert app.VERSION"
EXPOSE 8085 8099
CMD ["python", "/app/app.py"]
