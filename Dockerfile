FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1
COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts
RUN useradd --create-home appuser \
    && mkdir -p /data && chown appuser /data
RUN chmod -R a+rX /app
USER appuser
ENV SANDBOX_ROOT=/data SANDBOX_DB=/data/audit.sqlite3 SANDBOX_HOST=0.0.0.0 SANDBOX_PORT=8091
EXPOSE 8091
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:'+os.environ['SANDBOX_PORT']+'/health')" || exit 1
CMD ["python", "-m", "agent_tool_sandbox", "serve"]
