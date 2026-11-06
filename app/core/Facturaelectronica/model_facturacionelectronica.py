import datetime

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.database import Base


class ProveedorFE(Base):
    """Catalogo global de proveedores de facturacion electronica soportados (sin id_emp).
    Solo datos que varian sin desplegar (URLs); las capacidades de cada proveedor
    viven en su adaptador de codigo. Se siembra por migracion."""
    __tablename__ = "m_proveedor_fe"
    __table_args__ = {"schema": "public"}

    id = Column(Integer, primary_key=True)
    codigo = Column(String(20), nullable=False, unique=True)
    nombre = Column(String(60), nullable=False)
    url_sandbox = Column(String(200), nullable=False)
    url_produccion = Column(String(200), nullable=False)
    activo = Column(Boolean, nullable=False, default=True)


class FacturacionElectronicaConf(Base):
    """Configuracion de facturacion electronica de la empresa (singleton por id_emp)."""
    __tablename__ = "m_facturacionelectronica"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    id_proveedor = Column(Integer, ForeignKey("public.m_proveedor_fe.id"), nullable=False)
    activo = Column(Boolean, nullable=False, default=False)
    ambiente = Column(String(12), nullable=False, default="SANDBOX")
    # JSON cifrado con SECRETS_KEY (app/core/cifrado.py). Nunca se devuelve por la API.
    credenciales = Column(Text, nullable=True)
    enviar_email = Column(Boolean, nullable=False, default=True)
    timeout_pos_seg = Column(Integer, nullable=False, default=8)
    fecha_mod = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    logs = Column(JSON, nullable=True)

    proveedor = relationship("ProveedorFE")

    @property
    def credenciales_configuradas(self) -> bool:
        return bool(self.credenciales)


class FacturaElectronica(Base):
    """Cola de envio (outbox) y resultado de la factura electronica de una venta. Se inserta en la
    MISMA transaccion de la venta (ver repository_facturacionelectronica.encolar_factura) y despues
    la toma quien envia. No es un ledger `p_`: se escribe desde el repository normal."""
    __tablename__ = "t_facturaelectronica"
    __table_args__ = {"schema": "public"}

    ESTADOS = ("PENDIENTE", "ENVIANDO", "VALIDADA", "ERROR_DATOS", "RECHAZADA")

    id = Column(Integer, primary_key=True)
    id_emp = Column(Integer, nullable=False)
    id_trans = Column(BigInteger, nullable=False)
    id_proveedor = Column(Integer, ForeignKey("public.m_proveedor_fe.id"), nullable=False)
    # `{id_emp}-{codigo_unico}`: llave de idempotencia ante el proveedor
    reference_code = Column(String(60), nullable=False)
    estado = Column(String(15), nullable=False, default="PENDIENTE")
    intentos = Column(Integer, nullable=False, default=0)
    proximo_intento = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    enviando_desde = Column(DateTime, nullable=True)
    codigo_error = Column(String(30), nullable=True)
    ultimo_error = Column(Text, nullable=True)
    prefijo_fiscal = Column(String(10), nullable=True)
    numero_fiscal = Column(BigInteger, nullable=True)
    cufe = Column(String(200), nullable=True)
    qr_url = Column(Text, nullable=True)
    public_url = Column(Text, nullable=True)
    validada_en = Column(DateTime, nullable=True)
    errores_dian = Column(JSONB, nullable=True)
    total_proveedor = Column(Numeric(14, 2), nullable=True)
    diferencia_total = Column(Numeric(14, 2), nullable=True)
    payload = Column(JSONB, nullable=True)
    respuesta = Column(JSONB, nullable=True)
    creada_en = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    fecha_mod = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
