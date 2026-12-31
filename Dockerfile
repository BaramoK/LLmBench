FROM python:3.10-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src/ src/
COPY web/ web/
RUN pip install --no-cache-dir .

ENV LLMBENCH_WEB_HOST=0.0.0.0
ENV LLMBENCH_WEB_PORT=8000
EXPOSE 8000
CMD ["python", "web/server.py"]