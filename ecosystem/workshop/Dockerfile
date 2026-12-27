FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --only-binary=:all: tiktoken==0.14.0
WORKDIR /service
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp MYAGENTS_HOME=/state/myagents TIKTOKEN_CACHE_DIR=/tokenizer
RUN pip install --no-cache-dir --only-binary=:all: pydantic==2.12.5
COPY service.py probes.py .
USER 65532
CMD ["python", "service.py"]
