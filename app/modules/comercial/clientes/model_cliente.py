from sqlalchemy import Boolean, Column, Integer, Numeric, Sequence, String, DateTime, JSON, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.ext.associationproxy import association_proxy
from app.database import Base
import datetime

class Cliente(Base): 
    __tablename__ = "m_clientes"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    id_cliente = Column(Integer,Sequence("m_clientes_id_cliente_seq"), primary_key=True, index=True, autoincrement=True)
    id_persona = Column(Integer, ForeignKey("public.m_personas.id_persona"), nullable=False)
    cod_tit = Column(String(50), unique=True, nullable=False)
    nom_cliente = Column(String(100), nullable=False)
    activo = Column(Boolean, nullable=False)
    observacion = Column(String(250), nullable=False)
    logs = Column(JSON, nullable=True)
    fecha_mod = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    # Relación para obtener datos de la persona asociada
    persona = relationship("Persona", back_populates="cliente")

    # Responsabilidades fiscales DIAN (tabla hija); `responsabilidades` expone solo los codigos.
    responsabilidades_rel = relationship(
        "ClienteResponsabilidad", cascade="all, delete-orphan", lazy="selectin")
    responsabilidades = association_proxy("responsabilidades_rel", "cod_dian")


class ClienteResponsabilidad(Base):
    __tablename__ = "m_clientes_responsabilidad"
    __table_args__ = {"schema": "public"}

    id_cliente = Column(Integer, ForeignKey("public.m_clientes.id_cliente", ondelete="CASCADE"), primary_key=True)
    cod_dian = Column(String(10), primary_key=True)
    # tipo_dian es una columna generada constante (RESP_FISCAL) que solo sirve a la FK
    # compuesta con m_dian_catalogo: el ORM no la ve.
