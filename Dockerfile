# Container recipe for Hugging Face Spaces (or any Docker host).
# Build:  docker build -t twiggy-genie .
# Run:    docker run -p 7860:7860 --env-file .env twiggy-genie
FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PORT=7860

RUN pip install --no-cache-dir uv
WORKDIR /app

# 1) dependencies first (cached between builds unless pyproject/uv.lock change)
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# 2) then the code and dataset
COPY . .

# Hugging Face runs the container as user 1000; make sure it can read everything.
RUN chmod -R a+rX /app
EXPOSE 7860
CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]
