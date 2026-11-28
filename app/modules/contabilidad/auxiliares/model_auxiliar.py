from sqlalchemy import Column, Integer, SmallInteger, String, Boolean, DateTime, JSON, ForeignKey, UniqueConstraint
import datetime
from app.database import Base


class AuxiliarContable(Base):
    """Auxiliares contables (fase 0 de contabilidad). Las FK entre catalogos son compuestas
    (id_emp, id) en la BD; aqui basta declarar las columnas."""
    __tablename__ = "m_auxiliarcontable"
    __table_args__ = (
        UniqueConstraint('id_emp', 'codigo', name='m_auxiliarcontable_unique'),
        {"schema": "public"}
    )

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    codigo = Column(String(15), nullable=False)
    nombre = Column(String(100), nullable=False)
    tipo = Column(String(10), nullable=False)
    analiza_titular = Column(Boolean, nullable=False, default=False)
    tipo_titular = Column(String(10), nullable=True)
    analiza_documento = Column(Boolean, nullable=False, default=False)
    analiza_vencimiento = Column(Boolean, nullable=False, default=False)
    signo = Column(SmallInteger, nullable=False, default=1)
    es_disponible = Column(Boolean, nullable=False, default=False)
    es_conciliable = Column(Boolean, nullable=False, default=False)
    exige_centro_costo = Column(Boolean, nullable=False, default=False)
    exige_negocio = Column(Boolean, nullable=False, default=False)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)
