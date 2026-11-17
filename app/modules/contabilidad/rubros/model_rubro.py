from sqlalchemy import Column, Integer, SmallInteger, String, Boolean, DateTime, JSON, ForeignKey, UniqueConstraint
import datetime
from app.database import Base


class Rubro(Base):
    """Rubros contables (fase 0 de contabilidad). Las FK entre catalogos son compuestas
    (id_emp, id) en la BD; aqui basta declarar las columnas."""
    __tablename__ = "m_rubro"
    __table_args__ = (
        UniqueConstraint('id_emp', 'codigo', name='m_rubro_unique'),
        {"schema": "public"}
    )

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    codigo = Column(String(15), nullable=False)
    nombre = Column(String(100), nullable=False)
    id_padre = Column(Integer, nullable=True)
    estado = Column(String(10), nullable=False)
    orden = Column(Integer, nullable=False, default=0)
    signo_presentacion = Column(SmallInteger, nullable=False, default=1)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)
