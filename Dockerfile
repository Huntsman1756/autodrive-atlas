# Imagen única de AutoDrive Atlas (web y recolector). Nunca corre como root: uid 10001.
FROM python:3.12-slim-bookworm
RUN useradd --uid 10001 --no-create-home app && install -d -o 10001 -g 10001 /datos
WORKDIR /srv/autodrive
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY app/static app/static
COPY data data
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 AUTODRIVE_DB=/datos/autodrive.db
USER 10001:10001
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
