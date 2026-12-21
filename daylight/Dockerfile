FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app.py feeds.py catalog.py extensions.py market.py ./
COPY web ./web
EXPOSE 8085 8099
CMD ["python", "/app/app.py"]
