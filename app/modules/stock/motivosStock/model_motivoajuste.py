from sqlalchemy import Column, Integer, String, Boolean, DateTime, JSON, ForeignKey, UniqueConstraint
from sqlalchemy.ext.declarative import declarative_base
import datetime
from sqlalchemy.orm import relationship
from app.database import Base

class MotivoAjuste(Base):
    __tablename__ = "m_motivoajuste"
    __table_args__ = (
        UniqueConstraint('id_emp', 'cod_motivo', name='m_motivoajuste_unique'),
        {"schema": "public"}
    )

    id = Column(Integer, primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    cod_motivo = Column(String(10), nullable=False)
    nom_motivo = Column(String(80), nullable=False)
    signo = Column(Integer, nullable=False)
    activo = Column(Boolean, nullable=False)
    # Cuenta de gasto/ingreso por ajuste (FK compuesta (id_emp, id) -> m_cuentacontable en la BD). Opcional.
    id_cuenta = Column(Integer, nullable=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)

    #Relaciones
    ajustes = relationship(
        "AjusteStock", 
        back_populates="motivo",
        primaryjoin="MotivoAjuste.id == AjusteStock.id_motivo"
    )