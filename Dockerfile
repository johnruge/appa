# Two images from one file. Build from the repository root.
#   --target caddy   Caddy with the built page inside it (the only public door)
#   --target app     the Python program: the API (python -m appa.web), `appa poll`, `appa migrate`
# A plain `docker build` gives the app image.

# ---- the page (React + Vite) --------------------------------------------------------------------------
FROM node:24-alpine AS page
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web ./
RUN npm run build

# ---- Caddy with the page ------------------------------------------------------------------------------
FROM caddy:2-alpine AS caddy
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=page /web/dist /srv
# Healthy means Caddy has the page and can reach the API (through a site only reachable inside).
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --start-interval=1s \
  CMD wget -qO /dev/null http://127.0.0.1:8082/index.html && wget -qO /dev/null http://127.0.0.1:8082/health

# ---- the small language model that matches résumés (appa/match/model.py lists the same files and checksums) --------
# mdbr-leaf-ir by MongoDB, Apache-2.0. Fetched here, checked, and never at run time: the API has no way out.
FROM scratch AS model
ARG MODEL=https://huggingface.co/MongoDB/mdbr-leaf-ir/resolve/4262131b32c3182bd06e67e92ae69d7bd66e0c5c
ADD --chmod=644 --checksum=sha256:da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0 \
  $MODEL/tokenizer.json /model/
ADD --chmod=644 --checksum=sha256:8c08cb4ecc00bad721b117a85738c537ceb9b85b3eedc52d9c6906fddaa55718 \
  $MODEL/onnx/model_quantized.onnx /model/
ADD --chmod=644 --checksum=sha256:e77ea96a124230e23e5bac8e26c3ffe5410154973d8635673fa0220b06c13f8b \
  $MODEL/onnx/model_quantized.onnx_data /model/

# ---- the Python program -------------------------------------------------------------------------------
FROM python:3.14-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
WORKDIR /app
COPY pyproject.toml ./
COPY appa ./appa
COPY migrations ./migrations
# Editable, so the code (and migrations/ beside it) stays in /app where appa/store/migrate.py looks.
RUN /venv/bin/pip install -e . && /venv/bin/python -m compileall -q /app/appa

FROM python:3.14-slim AS app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/venv/bin:$PATH MODEL_DIR=/model
COPY --from=model /model /model
COPY --from=build /venv /venv
COPY --from=build /app /app
WORKDIR /app
USER 65532:65532
CMD ["python", "-m", "appa.web"]
