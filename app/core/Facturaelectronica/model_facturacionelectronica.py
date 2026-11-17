import datetime

from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, func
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
    # Datos legales del proveedor tecnologico: se imprimen en la representacion grafica de la factura
    razon_social = Column(String(100), nullable=True)
    nit = Column(String(20), nullable=True)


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
    proximo_intento = Column(DateTime, nullable=False, server_default=func.now())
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
    # Resolucion de numeracion con la que se valido ESTA factura (copia, para reimprimir facturas viejas tal como salieron)
    resolucion_numero = Column(String(30), nullable=True)
    resolucion_fecha = Column(Date, nullable=True)
    resolucion_vigencia_hasta = Column(Date, nullable=True)
    rango_desde = Column(BigInteger, nullable=True)
    rango_hasta = Column(BigInteger, nullable=True)
    total_proveedor = Column(Numeric(14, 2), nullable=True)
    diferencia_total = Column(Numeric(14, 2), nullable=True)
    # JSON (no JSONB): conserva el orden de los campos tal como se envio (cabecera, cliente, items al final)
    payload = Column(JSON, nullable=True)
    respuesta = Column(JSONB, nullable=True)
    creada_en = Column(DateTime, nullable=False, server_default=func.now())
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())


class FacturaElectronicaEvento(Base):
    """Historia del ciclo de vida de una factura electronica: un registro por hecho (creada, cada intento de envio con su
    resultado y duracion, reenvio manual, edicion de la venta, recuperacion de una fila atascada). Solo se agrega: nunca se
    actualiza. Se escribe en la misma transaccion que el cambio de estado (ver repository_facturacionelectronica.registrar_evento)."""
    __tablename__ = "t_fe_evento"
    __table_args__ = {"schema": "public"}

    TIPOS = ("CREADA", "INTENTO", "REENVIO", "EDICION", "RECUPERADA", "ELIMINACION")

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    id_emp = Column(Integer, nullable=False)
    id_trans = Column(BigInteger, nullable=False)
    id_factura_e = Column(Integer, ForeignKey("public.t_facturaelectronica.id", ondelete="CASCADE"), nullable=False)
    fecha = Column(DateTime, nullable=False, server_default=func.now())
    tipo = Column(String(15), nullable=False)
    estado = Column(String(15), nullable=True)            # estado en que quedo la factura despues del hecho
    codigo_error = Column(String(30), nullable=True)
    mensaje = Column(Text, nullable=True)
    origen = Column(String(15), nullable=True)            # VENTA, POS, DIRECTA, WORKER, MONITOR
    intento = Column(Integer, nullable=True)
    duracion_ms = Column(Integer, nullable=True)
    http_estado = Column(Integer, nullable=True)
    usuario = Column(String(50), nullable=True)
    detalle = Column(JSONB, nullable=True)

