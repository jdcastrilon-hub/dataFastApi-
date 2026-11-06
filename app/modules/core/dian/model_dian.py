from sqlalchemy import Boolean, Column, String
from app.database import Base


# Catalogo global de codigos DIAN/Factus (tablas de referencia oficiales): una sola
# tabla con varios "tipos" (UNIDAD_MEDIDA, MEDIO_PAGO, TIPO_DOCUMENTO, IMPUESTO,
# PAIS). Los maestros que necesitan un codigo (m_unidades, m_mediopagos, ...) lo
# referencian con `cod_dian` + FK compuesta (tipo_dian, cod_dian) - ver spec
# docs/tecnica/specs/comercial/facturacion-electronica.md.
class DianCatalogo(Base):
    __tablename__ = "m_dian_catalogo"
    __table_args__ = {"schema": "public"}

    tipo = Column(String(20), primary_key=True)
    codigo = Column(String(10), primary_key=True)
    nombre = Column(String(200), nullable=False)
    activo = Column(Boolean, nullable=False, default=True)
