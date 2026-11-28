from sqlalchemy import (
    BigInteger, Column, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, func, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.database import Base


class ComprobanteContable(Base):
    """Cabecera del comprobante contable manual (t_comprobantecontable). Las FK compuestas (id_emp, ...) hacia los
    catalogos viven en la BD; aqui basta declarar las columnas. El ledger p_contable NO tiene modelo: solo lo
    escribe sp_contable_comprobante."""
    __tablename__ = "t_comprobantecontable"
    __table_args__ = {"schema": "public"}

    id_trans = Column(BigInteger, primary_key=True, server_default=text("nextval('public.id_transaccion'::regclass)"))
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    id_tipocomprobante = Column(Integer, nullable=False)
    tipo_comprobante = Column(String(4), nullable=False)
    nro_comprobante = Column(Integer, nullable=False)
    fec_doc = Column(Date, nullable=False)
    referencia = Column(String(250), nullable=False)
    # Solo en un comprobante de reversa: el comprobante que reversa (UNIQUE: no se reversa dos veces)
    id_trans_reversado = Column(BigInteger, nullable=True)
    total = Column(Numeric(18, 2), nullable=False, default=0)
    # Cuando y quien lo digito: se llenan al crear y nunca se actualizan
    fecha_registro = Column(DateTime, nullable=False, server_default=func.now())
    usuario_registro = Column(String(50), nullable=True)
    usuario_mod = Column(String(50), nullable=True)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())
    logs = Column(JSON, nullable=True)

    detalles = relationship(
        "DetalleComprobanteContable", cascade="all, delete-orphan", order_by="DetalleComprobanteContable.linea")


class DetalleComprobanteContable(Base):
    """Linea del comprobante (td_comprobantecontable): una cuenta, con debito O credito."""
    __tablename__ = "td_comprobantecontable"
    __table_args__ = {"schema": "public"}

    id_trans = Column(BigInteger, ForeignKey("public.t_comprobantecontable.id_trans", ondelete="CASCADE"), primary_key=True)
    linea = Column(Integer, primary_key=True)
    id_emp = Column(Integer, nullable=False)
    id_cuenta = Column(Integer, nullable=False)
    id_persona = Column(Integer, nullable=True)
    id_centro_costo = Column(Integer, nullable=True)
    id_negocio = Column(Integer, nullable=True)
    documento = Column(String(16), nullable=True)
    nro_docum = Column(Integer, nullable=True)
    serie_docum = Column(String(8), nullable=True)
    documento_ref = Column(String(16), nullable=True)
    nro_ref = Column(Integer, nullable=True)
    serie_ref = Column(String(8), nullable=True)
    fec_venc = Column(Date, nullable=True)
    detalle = Column(String(250), nullable=True)
    debito = Column(Numeric(18, 2), nullable=False, default=0)
    credito = Column(Numeric(18, 2), nullable=False, default=0)


class ComprobanteEliminado(Base):
    """Constancia de un comprobante eliminado (periodo abierto): explica el hueco del consecutivo y guarda
    una copia de sus lineas. Sobrevive al borrado, a diferencia de `logs`."""
    __tablename__ = "t_comprobantecontable_eliminado"
    __table_args__ = {"schema": "public"}

    id_eliminado = Column(BigInteger, primary_key=True, autoincrement=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    id_trans = Column(BigInteger, nullable=False)
    tipo_comprobante = Column(String(4), nullable=False)
    nro_comprobante = Column(Integer, nullable=False)
    fec_doc = Column(Date, nullable=False)
    referencia = Column(String(250), nullable=True)
    total = Column(Numeric(18, 2), nullable=False, default=0)
    fecha_registro = Column(DateTime, nullable=True)
    usuario_registro = Column(String(50), nullable=True)
    fecha_eliminacion = Column(DateTime, nullable=False, server_default=func.now())
    usuario_eliminacion = Column(String(50), nullable=True)
    motivo = Column(String(250), nullable=False)
    lineas = Column(JSONB, nullable=False)
