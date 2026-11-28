from sqlalchemy import Column, Integer, SmallInteger, String, Boolean, DateTime, JSON, ForeignKey, UniqueConstraint
import datetime
from app.database import Base


class TipoComprobante(Base):
    """Tipos de comprobante (fase 0 de contabilidad). Las FK entre catalogos son compuestas
    (id_emp, id) en la BD; aqui basta declarar las columnas."""
    __tablename__ = "m_tipocomprobante"
    __table_args__ = (
        UniqueConstraint('id_emp', 'codigo', name='m_tipocomprobante_unique'),
        {"schema": "public"}
    )

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    codigo = Column(String(4), nullable=False)
    nombre = Column(String(80), nullable=False)
    origen = Column(String(7), nullable=False, default='MANUAL')
    documento_sistema = Column(String(16), nullable=True)
    permite_manual = Column(Boolean, nullable=False, default=False)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)
