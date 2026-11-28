from sqlalchemy import Column, Integer, String, Boolean, JSON, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base
from sqlalchemy.sql import func

class Bodega(Base):
    __tablename__ = "m_bodegas"
    __table_args__ = {"schema": "public"}

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    id_sucursal = Column(Integer,ForeignKey("public.m_sucursales.id"),  nullable=False)
    cod_bodega = Column(String(20), nullable=False)
    nom_bodega = Column(String(80), nullable=False)
    principal = Column(Boolean, nullable=False, default=False)
    tiene_ubicaciones = Column(String(2), nullable=False)
    activo = Column(Boolean, nullable=False)
    logs = Column(JSON, nullable=True)
    fecha_mod = Column(DateTime, onupdate=func.now(), nullable=True)

    #Relaciones
    sucursal = relationship("Sucursal", back_populates="bodegas")
    compras = relationship(
        "Compra", 
        back_populates="bodega",
        primaryjoin="Bodega.id == Compra.id_bodega"
    ) 
    ajustes = relationship(
        "AjusteStock",
        back_populates="bodega",
        primaryjoin="Bodega.id == AjusteStock.id_bodega"
    )
    traslados_origen = relationship(
        "TrasladoStock",
        back_populates="bodega_origen",
        foreign_keys="TrasladoStock.id_bodega_origen"
    )
    traslados_destino = relationship(
        "TrasladoStock",
        back_populates="bodega_destino",
        foreign_keys="TrasladoStock.id_bodega_destino"
    )

    # Codigo unico por empresa (no por sucursal), ver migracion ba7abfa79763
    __table_args__ = (
        UniqueConstraint('id_emp', 'cod_bodega', name='m_bodegas_unique'),
    )