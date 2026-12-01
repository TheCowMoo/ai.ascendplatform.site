FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# curl is used by the container healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# constraints.txt is the exact, tested version set (generated on Linux/Python 3.12 by
# tools/lock_deps.sh or the CI "lock" artifact). requirements.txt says what we need;
# the constraints say which versions, so two builds months apart install the same thing.
COPY requirements.txt constraints.tx[t] ./
RUN pip install --upgrade pip     && if [ -f constraints.txt ]; then          pip install -r requirements.txt -c constraints.txt;        else          pip install -r requirements.txt;        fi

COPY . .

# Run as an unprivileged user.
RUN useradd --create-home --uid 10001 app && chown -R app:app /app

# Where provisioned site content lives (mounted from the host in compose).
RUN mkdir -p /srv/sites && chown -R app:app /srv/sites
USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

CMD ["uvicorn", "asgi:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
