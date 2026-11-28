from sqlalchemy import Column, Integer, SmallInteger, String, Boolean, DateTime, JSON, ForeignKey, UniqueConstraint
import datetime
from app.database import Base


class CentroCosto(Base):
    """Centros de costo (fase 0 de contabilidad). Las FK entre catalogos son compuestas
    (id_emp, id) en la BD; aqui basta declarar las columnas."""
    __tablename__ = "m_centrocosto"
    __table_args__ = (
        UniqueConstraint('id_emp', 'codigo', name='m_centrocosto_unique'),
        {"schema": "public"}
    )

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    codigo = Column(String(15), nullable=False)
    nombre = Column(String(100), nullable=False)
    id_padre = Column(Integer, nullable=True)
    imputable = Column(Boolean, nullable=False, default=True)
    id_sucursal = Column(Integer, nullable=True)
    nivel = Column(SmallInteger, nullable=False, default=1)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)
