FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Golden set + sample files for the Qualität page (evals.py). They live in ../samples, outside this
# build context, so the build passes them as a named context: --build-context samples=samples
COPY --from=samples . /samples
ENV SAMPLES_DIR=/samples

EXPOSE 8000
# Hosts like Render pass the port in $PORT; locally it stays 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
