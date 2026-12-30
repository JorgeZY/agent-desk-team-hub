ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
FROM ${PYTHON_IMAGE} AS dependencies
ARG PIP_NO_INDEX=0
COPY requirements.txt /build/requirements.txt
COPY deploy/wheels /build/wheels
RUN python -m pip install --no-cache-dir --disable-pip-version-check --only-binary=:all: \
    --require-hashes --find-links=/build/wheels --prefix=/install -r /build/requirements.txt

FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HUB_DATA=/data
RUN groupadd --gid 10001 desk && useradd --uid 10001 --gid 10001 --no-create-home \
    --shell /usr/sbin/nologin desk && install -d -o 10001 -g 10001 -m 0700 /data
COPY --from=dependencies /install/ /usr/local/
WORKDIR /app
COPY hub/ ./hub/
COPY isolation/ ./isolation/
COPY .claude-plugin/marketplace.json ./.claude-plugin/
COPY plugins/hub/ ./plugins/hub/
USER 10001:10001
RUN python -c "from hub.marketplace import archive; from hub.app import app; archive()"
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=4s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"]
CMD ["python","-m","uvicorn","hub.app:app","--host","0.0.0.0","--port","8080","--workers","1","--no-access-log","--no-proxy-headers","--ws-max-size","1024"]
