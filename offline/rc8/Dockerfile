FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 HOME=/tmp
WORKDIR /app
RUN --network=none --mount=type=bind,source=wheels,target=/wheels,readonly \
    set -eu; test "$(dpkg --print-architecture)" = arm64; \
    for pkg in passwd login.defs; do \
      dpkg --compare-versions "$(dpkg-query -W -f='${Version}' "$pkg")" ge '1:4.17.5-0+deb13u1'; \
    done; \
    python -m pip install --no-index --no-cache-dir --find-links=/wheels \
      --only-binary=:all: --require-hashes -r /wheels/requirements-arm64.txt; \
    python -m pip check; \
    python -m pip uninstall -y pip; \
    python -c 'import shutil,ensurepip,pathlib; shutil.rmtree(pathlib.Path(ensurepip.__file__).parent)'; \
    useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser
COPY bundle /app/bundle
COPY aws_job.py queue_worker.py deployment.json /app/
USER 10001
ENTRYPOINT ["python", "/app/queue_worker.py"]
