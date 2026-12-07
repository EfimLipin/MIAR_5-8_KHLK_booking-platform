FROM python:3.12-slim
WORKDIR /workspace
COPY tests/requirements-full.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY . /workspace
CMD ["pytest", "-q"]
