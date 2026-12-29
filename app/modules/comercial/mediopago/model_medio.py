from datetime import datetime
from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, DateTime, JSON, false
from sqlalchemy.orm import relationship
from app.database import Base

class MedioPago(Base):
    __tablename__ = "m_mediopagos"
    __table_args__ = {"schema": "public"}

    id = Column(Integer, primary_key=True, nullable=False)
    tipo = Column(String(20), nullable=False)
    orden = Column(Integer, nullable=True)
    id_emp = Column(Integer, nullable=False)
    # Nullable: solo aplica a medios de pago que liquidan en una cuenta bancaria
    # fija (Transferencia, Tarjeta) - Efectivo queda sin banco porque el destino
    # ya se resuelve por la caja de la venta (ver project_data_tesoreria_module).
    id_banco = Column(Integer, ForeignKey("m_banco.id"), nullable=True)
    # Codigo DIAN/Factus del medio de pago (m_dian_catalogo, tipo MEDIO_PAGO). Lo elige
    # el contador por empresa: no se siembra. La FK compuesta con la columna generada
    # tipo_dian vive solo en la BD.
    cod_dian = Column(String(10), nullable=True)
    # Cuenta contable para medios SIN caja ni banco (credito, tarjeta por cobrar...): FK compuesta en la BD. Opcional.
    id_cuenta = Column(Integer, nullable=True)
    # El medio «Credito» de la empresa (uno solo): lo pone el servidor en las ventas a credito y no se ofrece en
    # los combos. No mueve caja ni banco; la deuda la anota sp_comercial_ventapos en la cartera.
    es_credito = Column(Boolean, nullable=False, default=False, server_default=false())
    fecha_mod = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    logs = Column(JSON, nullable=True)

    banco = relationship("Banco")
