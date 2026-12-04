# Backend (BAP) image. Build context is the repo root so the seed script can be copied in.
FROM python:3.12-slim
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ /srv/backend/
COPY seed/ /srv/seed/
