from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, SmallInteger, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base
from app.modules.core.menus.model_menu import Menu


class Reporte(Base):
    """Un informe de un monitor. El catalogo se administra por migracion."""
    __tablename__ = "md_reporte"
    __table_args__ = {"schema": "public"}

    id_reporte = Column(Integer, primary_key=True)
    # Menu (model_menu.py) no declara schema: la FK va sin "public."
    id_menu = Column(Integer, ForeignKey("md_menu.id_menu"), nullable=False)
    codigo = Column(String(40), nullable=False, unique=True)
    nombre = Column(String(80), nullable=False)
    orden = Column(SmallInteger, nullable=False, default=0)
    activo = Column(Boolean, nullable=False, default=True)

    menu = relationship(Menu)
    acciones = relationship("ReporteAccion", back_populates="reporte", order_by="ReporteAccion.orden")


class ReporteAccion(Base):
    __tablename__ = "md_reporte_accion"
    __table_args__ = {"schema": "public"}

    id_reporte_accion = Column(Integer, primary_key=True)
    id_reporte = Column(Integer, ForeignKey("public.md_reporte.id_reporte"), nullable=False)
    codigo = Column(String(30), nullable=False)
    nombre = Column(String(60), nullable=False)
    # True = cambia datos (ej. ajustar costo)
    modifica = Column(Boolean, nullable=False, default=False)
    orden = Column(SmallInteger, nullable=False, default=0)

    reporte = relationship("Reporte", back_populates="acciones")


class EmpresaXReporte(Base):
    """Interruptor por empresa. Sin fila, el informe esta encendido (igual que los modulos)."""
    __tablename__ = "md_empresaxreporte"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    id_reporte = Column(Integer, ForeignKey("public.md_reporte.id_reporte"), primary_key=True)
    activo = Column(Boolean, nullable=False)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class RolReporte(Base):
    """Plantilla del rol: la carga inicial de sus usuarios. No es lo que se valida."""
    __tablename__ = "md_rol_reporte"
    __table_args__ = {"schema": "public"}

    id_rol = Column(Integer, ForeignKey("public.md_rol.id_rol"), primary_key=True)
    id_reporte_accion = Column(Integer, ForeignKey("public.md_reporte_accion.id_reporte_accion"), primary_key=True)
    otorgado_por = Column(Integer, nullable=True)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())


class UsuarioReporte(Base):
    """Permiso real: lo que el usuario puede ver y hacer en los informes de una empresa."""
    __tablename__ = "md_usuario_reporte"
    __table_args__ = {"schema": "public"}

    id_usuario = Column(Integer, ForeignKey("public.md_usuarios.id_usuario"), primary_key=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    id_reporte_accion = Column(Integer, ForeignKey("public.md_reporte_accion.id_reporte_accion"), primary_key=True)
    otorgado_por = Column(Integer, nullable=True)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())
