# Mock IES provider (BPP) image. Runs as package mock_ies so imports match local tests.
FROM python:3.12-slim
WORKDIR /srv
COPY mock_ies/requirements.txt mock_ies/requirements.txt
RUN pip install --no-cache-dir -r mock_ies/requirements.txt
COPY mock_ies/ /srv/mock_ies/
CMD ["uvicorn", "mock_ies.main:app", "--host", "0.0.0.0", "--port", "8401"]
