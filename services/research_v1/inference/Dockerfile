FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
WORKDIR /app
COPY bundle/requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir torch==2.15.0 torchvision==0.29.2 --index-url https://download.pytorch.org/whl/cpu && python -m pip install --no-cache-dir -r /tmp/requirements.txt boto3==1.44.6 && python -m pip check
RUN useradd --create-home --uid 10001 appuser
COPY --chown=appuser:appuser bundle /app/bundle
COPY --chown=appuser:appuser aws_job.py queue_worker.py deployment.json /app/
USER appuser
ENTRYPOINT ["python", "/app/queue_worker.py"]
