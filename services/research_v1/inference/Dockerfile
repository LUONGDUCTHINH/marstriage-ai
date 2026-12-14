FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2

WORKDIR /app

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y \
        --only-upgrade \
        --no-install-recommends \
        libssl3t64=3.5.10-1~deb13u1 \
        openssl=3.5.10-1~deb13u1 \
        openssl-provider-legacy=3.5.10-1~deb13u1 \
        libc6=2.41-12+deb13u6 \
        libc-bin=2.41-12+deb13u6 \
        libzstd1=1.5.7+dfsg-1+deb13u1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-linux-arm64.sha256.txt /tmp/requirements.sha256.txt

RUN --network=none \
    --mount=type=bind,source=wheelhouse,target=/wheelhouse,readonly \
    python -m pip install \
        --no-index \
        --find-links=/wheelhouse \
        --require-hashes \
        --force-reinstall \
        --only-binary=:all: \
        --no-cache-dir \
        -r /tmp/requirements.sha256.txt \
    && python -m pip check

RUN useradd --create-home --uid 10001 appuser

COPY bundle /app/bundle

COPY aws_job.py queue_worker.py deployment.json /app/

USER appuser

ENTRYPOINT ["python", "/app/queue_worker.py"]
