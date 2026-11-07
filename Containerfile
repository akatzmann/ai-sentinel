FROM python:3.12-slim

# Prevent python from buffering stdout/stderr
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Install runtime dependencies
RUN pip install --no-cache-dir cryptography

# Create non-root user and directories
RUN useradd -u 1000 -m -s /bin/bash sentinel \
    && mkdir -p /app /keys /data \
    && chown -R sentinel:sentinel /app /keys /data

WORKDIR /app

# Copy application source code
COPY src/ /app/src/

# Configure Python search path
ENV PYTHONPATH=/app/src

# Volumes for read-only keys and writeable persistent SQLite data
VOLUME ["/keys", "/data"]

# Expose default proxy port
EXPOSE 8088

# Switch to non-root execution
USER sentinel

ENTRYPOINT ["python3", "-m", "ai_sentinel"]
CMD ["--host", "0.0.0.0", "--port", "8088"]
