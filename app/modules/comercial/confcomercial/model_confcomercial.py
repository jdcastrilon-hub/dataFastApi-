from datetime import datetime
from sqlalchemy import Column, Integer, Boolean, ForeignKey, DateTime, JSON, Numeric, String
from sqlalchemy.orm import relationship
from app.database import Base


class ConfComercial(Base):
    __tablename__ = "m_confcomercial"
    # Rol/Bodega (relaciones de abajo) estan registradas con schema="public"
    # explicito en sus propios modelos - sin esto aca, SQLAlchemy no puede
    # resolver el join automatico entre 'm_confcomercial' y 'public.m_bodegas'.
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    precio_cero_editable = Column(Boolean, nullable=False, default=False)
    # Marca unica por empresa: las listas de precios guardan precios CON IVA
    # (true) o NETOS (false, comportamiento historico). Se bloquea desde la app
    # una vez que la empresa tiene algun precio cargado (ver repository_confcomercial).
    precio_incluye_iva = Column(Boolean, nullable=False, default=False)
    # Placeholders sin funcionalidad propia todavia (reimpresion de factura,
    # devolucion de venta) - agregados a peticion explicita para no migrar de
    # nuevo cuando esas pantallas se construyan.
    reimpresion_factura_permitida = Column(Boolean, nullable=False, default=False)
    # Sin prefijo "public." a proposito: model_bodega.py declara __table_args__
    # dos veces (schema="public" primero, un UniqueConstraint despues que lo
    # pisa sin querer), asi que la tabla real queda registrada como "m_bodegas"
    # a secas pese a lo que el codigo de ese archivo parece decir.
    id_bodega_devoluciones = Column(Integer, ForeignKey("m_bodegas.id"), nullable=True)
    fecha_mod = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    logs = Column(JSON, nullable=True)

    bodega_devoluciones = relationship("Bodega")


class ConfComercialDctoRol(Base):
    __tablename__ = "m_confcomercial_dctoxrol"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    id_rol = Column(Integer, ForeignKey("public.md_rol.id_rol"), primary_key=True)
    max_descuento = Column(Numeric(5, 2), nullable=False)
    # Inactivo: el rol conserva su porcentaje pero ve bloqueado el "Descuento" de la venta
    activo = Column(Boolean, nullable=False, default=True)

    rol = relationship("Rol")


class ConfLotes(Base):
    """Configuracion de lotes en la venta (venta directa / POS), una fila por empresa.
    Sin fila = valores por defecto (ver repository_confcomercial.get_conflotes)."""
    __tablename__ = "m_conflotes"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    # 'manual': el usuario elige el lote. 'sugerido': el sistema preselecciona el lote
    # con vencimiento mas proximo (el usuario puede cambiarlo).
    lote_modo = Column(String(10), nullable=False, default="manual")
    # Semaforo: verde = vence en mas de dias_amarillo; amarillo = dias_amarillo o menos;
    # rojo = dias_rojo o menos; vencido = fecha anterior a hoy.
    dias_amarillo = Column(Integer, nullable=False, default=30)
    dias_rojo = Column(Integer, nullable=False, default=3)
    color_verde = Column(String(7), nullable=False, default="#2E7D32")
    color_amarillo = Column(String(7), nullable=False, default="#F9A825")
    color_rojo = Column(String(7), nullable=False, default="#C62828")
    color_vencido = Column(String(7), nullable=False, default="#6A1B9A")
    fecha_mod = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    logs = Column(JSON, nullable=True)
