from sqlalchemy import Column, Integer, SmallInteger, String, Boolean, DateTime, JSON, ForeignKey, UniqueConstraint
import datetime
from app.database import Base


class CuentaContable(Base):
    """Plan de cuentas (fase 0 de contabilidad). Las FK entre catalogos son compuestas
    (id_emp, id) en la BD; aqui basta declarar las columnas."""
    __tablename__ = "m_cuentacontable"
    __table_args__ = (
        UniqueConstraint('id_emp', 'codigo', name='m_cuentacontable_unique'),
        {"schema": "public"}
    )

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    codigo = Column(String(20), nullable=False)
    nombre = Column(String(150), nullable=False)
    id_padre = Column(Integer, nullable=True)
    tipo = Column(String(11), nullable=False)
    naturaleza = Column(String(1), nullable=False)
    imputable = Column(Boolean, nullable=False, default=False)
    id_auxiliar = Column(Integer, nullable=True)
    exige_centro_costo = Column(Boolean, nullable=True)
    exige_negocio = Column(Boolean, nullable=True)
    id_rubro = Column(Integer, nullable=True)
    cod_niif = Column(String(20), nullable=True)
    nivel = Column(SmallInteger, nullable=False, default=1)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)
