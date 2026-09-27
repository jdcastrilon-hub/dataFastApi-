from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.sql import func
from app.database import Base


class Moneda(Base):
    """Catalogo per-empresa (a diferencia de m_periodicidad/m_formulaprestamo,
    que son globales con opt-in): cada empresa maneja sus propias filas, mismo
    shape que m_banco/m_cajas/m_mediopagos."""

    __tablename__ = "m_moneda"
    __table_args__ = {"schema": "public"}

    id = Column(Integer, primary_key=True, autoincrement=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    codigo = Column(String(10), nullable=False)
    nombre = Column(String(50), nullable=False)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, default=func.now(), onupdate=func.now())
