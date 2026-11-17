from sqlalchemy import JSON, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, SmallInteger, String, func

from app.database import Base

# Texto de pie por defecto: tiene que coincidir con el DEFAULT de la columna (migracion b8d2f4a6c013)
TEXTO_PIE_DEFECTO = "Cambios dentro de 8 días con factura.\n¡Gracias por su compra!"


class ConfImpresion(Base):
    """Configuracion de impresion de la tirilla por empresa (singleton). Sin fila = valores por defecto,
    los resuelve el repository. Se edita en la seccion «Impresion» de la configuracion de facturacion
    electronica, pero existe aunque la facturacion electronica no este activa."""
    __tablename__ = "m_confimpresion"
    __table_args__ = (
        CheckConstraint("ancho_papel IN (58, 80)", name="ck_m_confimpresion_ancho"),
        {"schema": "public"},
    )

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    usar_logo = Column(Boolean, nullable=False, default=False)
    ancho_papel = Column(SmallInteger, nullable=False, default=80)
    texto_pie = Column(String(300), nullable=False, default=TEXTO_PIE_DEFECTO)
    mostrar_regimen = Column(Boolean, nullable=False, default=True)
    mostrar_ciiu = Column(Boolean, nullable=False, default=False)
    logs = Column(JSON, nullable=True)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())
