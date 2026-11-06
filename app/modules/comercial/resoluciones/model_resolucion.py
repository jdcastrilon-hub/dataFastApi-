import datetime
from typing import Optional

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import relationship

from app.database import Base


class Resolucion(Base):
    """Autorizacion de numeracion de documentos de venta (prefijo, rango, vigencia)
    y duena del consecutivo. Sin datos legales funciona como numeracion interna
    (prefijo + contador sin tope). Ver docs/tecnica/specs/comercial/resoluciones-numeracion.md"""
    __tablename__ = "m_resoluciones"
    __table_args__ = {"schema": "public"}

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    # NULL = vale para toda la empresa; con valor, solo para esa sucursal
    id_sucursal = Column(Integer, ForeignKey("public.m_sucursales.id"), nullable=True)
    clase_docum = Column(String(20), nullable=False)
    prefijo = Column(String(8), nullable=False)
    nro_resolucion = Column(String(30), nullable=True)
    fecha_resolucion = Column(Date, nullable=True)
    vigencia_desde = Column(Date, nullable=True)
    vigencia_hasta = Column(Date, nullable=True)
    rango_desde = Column(Integer, nullable=True)
    rango_hasta = Column(Integer, nullable=True)
    # El consecutivo vive aqui: se avanza con UPDATE ... RETURNING dentro de la
    # transaccion del documento (repository_resolucion.tomar_numero)
    ultimo_numero = Column(Integer, nullable=False, default=0)
    # Id del rango en el proveedor de facturacion electronica de la empresa (p. ej.
    # numbering_range_id de Factus). La resolucion es el registro legal neutro; solo este
    # enlace cambia al cambiar de proveedor (ver core/Facturaelectronica).
    id_externo = Column(String(50), nullable=True)
    activo = Column(Boolean, nullable=False, default=True)
    fecha_mod = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)

    sucursal = relationship("Sucursal", viewonly=True)

    @property
    def siguiente_numero(self) -> int:
        return self.ultimo_numero + 1

    @property
    def restantes(self) -> Optional[int]:
        return None if self.rango_hasta is None else self.rango_hasta - self.ultimo_numero
