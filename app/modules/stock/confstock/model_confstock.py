from datetime import datetime
from sqlalchemy import Column, Integer, Boolean, ForeignKey, DateTime, JSON, Numeric
from app.database import Base


class ConfStock(Base):
    """Configuracion del modulo de Stock, una fila por empresa (singleton).
    Sin fila = valores por defecto (ver repository_confstock.get_confstock).
    Bloque General + bloque Inventario fisico (columnas con prefijo inv_)."""
    __tablename__ = "m_confstock"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)

    # --- General ---
    # Interruptor del sistema para la empresa: apagado, la UI de lotes no se muestra.
    # No reemplaza m_articulos.maneja_lote (por articulo) ni m_conflotes (semaforo).
    maneja_lotes = Column(Boolean, nullable=False, default=False)
    # Estado preseleccionado en los formularios de Stock (no es obligatorio).
    id_estado_default = Column(Integer, ForeignKey("public.m_estados.id"), nullable=True)

    # --- Inventario fisico ---
    inv_conteo_ciego = Column(Boolean, nullable=False, default=True)
    inv_tolerancia_pct = Column(Numeric(5, 2), nullable=True)
    inv_tolerancia_valor = Column(Numeric(18, 2), nullable=True)
    inv_id_motivo_sobrante = Column(Integer, ForeignKey("public.m_motivoajuste.id"), nullable=True)
    inv_id_motivo_faltante = Column(Integer, ForeignKey("public.m_motivoajuste.id"), nullable=True)

    fecha_mod = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    logs = Column(JSON, nullable=True)
