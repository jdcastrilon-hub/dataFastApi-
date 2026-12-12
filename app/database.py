import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

load_dotenv()

SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL")
if not SQLALCHEMY_DATABASE_URL:
    raise RuntimeError("Falta la variable de entorno DATABASE_URL (ver .env)")

# Zona horaria de la sesion de BD. Todo el sistema da por hecho America/Bogota (current_date,
# now(), conversion de la fecha que manda el navegador a la columna DATE...). Si no se fija,
# cada servidor usa la suya: el Postgres de Docker arranca en UTC y, pasadas las 7 pm hora
# Colombia, current_date y las fechas de los documentos ya son las del dia siguiente.
ZONA_HORARIA_BD = os.getenv("DB_TIMEZONE", "America/Bogota")

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"options": f"-c timezone={ZONA_HORARIA_BD}"},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependencia para inyectar la sesión en los endpoints (Como el EntityManager)
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()