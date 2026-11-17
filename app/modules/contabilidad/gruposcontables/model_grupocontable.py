from sqlalchemy import Column, Integer, SmallInteger, String, Boolean, DateTime, JSON, ForeignKey, UniqueConstraint
import datetime
from app.database import Base


class GrupoContable(Base):
    """Grupos contables (fase 0 de contabilidad). Las FK entre catalogos son compuestas
    (id_emp, id) en la BD; aqui basta declarar las columnas."""
    __tablename__ = "m_grupocontable"
    __table_args__ = (
        UniqueConstraint('id_emp', 'codigo', name='m_grupocontable_unique'),
        {"schema": "public"}
    )

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    codigo = Column(String(15), nullable=False)
    nombre = Column(String(100), nullable=False)
    id_cuenta_inventario = Column(Integer, nullable=True)
    id_cuenta_ingreso = Column(Integer, nullable=True)
    id_cuenta_costo = Column(Integer, nullable=True)
    id_cuenta_devolucion_venta = Column(Integer, nullable=True)
    id_cuenta_gasto = Column(Integer, nullable=True)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)
