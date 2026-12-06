# Imagen de la API de Nekoor (FastAPI). La misma imagen sirve para:
#   - la API:      comando por defecto (aplica las migraciones y arranca)
#   - el worker de facturacion electronica: comando  python -m app.core.Facturaelectronica.worker
# Usa la misma version de Python con la que se desarrolla.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENTORNO=produccion

WORKDIR /srv

# Primero las dependencias: si no cambian, Docker reutiliza esta capa y el despliegue es mas rapido
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# La aplicacion no corre como administrador del contenedor
RUN useradd --create-home --uid 10001 nekoor && chown -R nekoor /srv
USER nekoor

EXPOSE 8000

# Al arrancar: aplica las migraciones pendientes y levanta la API.
# Un solo proceso: el control de turnos y numeradores lo cuida la base de datos, y un unico
# proceso evita duplicar trabajos en segundo plano. Para escalar se agregan contenedores, no procesos.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
