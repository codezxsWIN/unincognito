FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements-lock.txt pyproject.toml README.md ./
COPY unincognito ./unincognito
RUN pip install --no-cache-dir -r requirements-lock.txt && pip install --no-cache-dir --no-deps .

FROM python:3.12-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production
RUN useradd --create-home --uid 10001 auditor && mkdir /data /app && chown auditor:auditor /data /app
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=20s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/ready',timeout=3).close()"
CMD ["python","-m","unincognito","--data","/data","saas-serve","--host","0.0.0.0","--port","8080"]
