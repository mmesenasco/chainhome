FROM python:3.13-slim AS build
RUN pip install --no-cache-dir uv==0.11.*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13-slim
LABEL org.opencontainers.image.source="https://github.com/mmesenasco/chainhome" \
      org.opencontainers.image.description="Self-hosted open-source early-warning radar" \
      org.opencontainers.image.licenses="Apache-2.0"
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin chainhome \
    && install -d -o 10001 -g 10001 /data
COPY --from=build /app/.venv /app/.venv
COPY LICENSE NOTICE /app/
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER 10001:10001
VOLUME /data
EXPOSE 8080 8087
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD ["chainhome", "healthcheck"]
CMD ["chainhome", "serve"]
