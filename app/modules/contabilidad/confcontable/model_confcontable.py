import datetime
from sqlalchemy import Column, Integer, String, Boolean, Date, DateTime, JSON, Numeric, ForeignKey
from app.database import Base


class ConfContable(Base):
    """Configuracion contable, una fila por empresa (singleton). Sin fila = valores por defecto
    (ver repository_confcontable.get_conf). Las FK a m_cuentacontable son compuestas (id_emp, id)
    en la BD."""
    __tablename__ = "m_confcontable"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    nivel_uso = Column(String(12), nullable=False, default="BASICO")
    # Interruptores de dimension: apagados, ninguna cuenta exige esa dimension
    usa_centro_costo = Column(Boolean, nullable=False, default=False)
    usa_negocio = Column(Boolean, nullable=False, default=False)
    usa_sucursal = Column(Boolean, nullable=False, default=False)
    fecha_inicio = Column(Date, nullable=True)
    # Bloquea todo documento/asiento con fecha igual o anterior (granularidad de mes)
    cerrado_hasta = Column(Date, nullable=True)
    id_cuenta_redondeo = Column(Integer, nullable=True)
    tolerancia_redondeo = Column(Numeric(12, 2), nullable=False, default=0)
    id_cuenta_resultado = Column(Integer, nullable=True)
    id_cuenta_utilidades = Column(Integer, nullable=True)
    plantilla_aplicada = Column(String(30), nullable=True)
    fecha_mod = Column(DateTime, nullable=False, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)
