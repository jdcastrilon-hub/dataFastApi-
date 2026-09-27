from datetime import datetime
from sqlalchemy import BigInteger, Column, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String
from sqlalchemy.orm import relationship
from app.database import Base


class Prestamo(Base):
    """t_prestamos: cabecera del contrato. id_cliente sin FK real (mismo
    criterio que el resto de tablas de cartera del proyecto: se resuelve por
    join explicito, no por constraint). Fase 1 (2026-09-17): solo guarda la
    cabecera + cronograma via ORM - el impacto a p_carteraclientes/
    p_movimientocajas (sp_prestamo_desembolso) queda para la fase 2, ver spec."""

    __tablename__ = "t_prestamos"
    __table_args__ = {"schema": "public"}

    id_trans = Column(BigInteger, primary_key=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    id_cliente = Column(Integer, nullable=False)
    documento = Column(String(16), nullable=False, default="PRESTAMO")
    nro_docum = Column(Integer, nullable=False)
    documento_ref = Column(String(16), nullable=True)
    nro_ref = Column(Integer, nullable=True)
    fec_desembolso = Column(Date, nullable=False)
    fec_fin = Column(Date, nullable=False)
    capital = Column(Numeric(14, 2), nullable=False)
    num_cuotas = Column(Integer, nullable=False)
    tasa_pct = Column(Numeric(5, 2), nullable=False)
    valor_cuota = Column(Numeric(14, 2), nullable=False)
    # m_cajas/m_banco no declaran __table_args__ con schema (a diferencia del
    # resto) - el FK debe referenciarlas sin prefijo "public." para que
    # SQLAlchemy las resuelva contra la misma Table ya registrada por
    # MCaja/Banco, si no la relationship() no encuentra el join.
    id_caja = Column(Integer, ForeignKey("m_cajas.id"), nullable=True)
    id_banco = Column(Integer, ForeignKey("m_banco.id"), nullable=True)
    id_mediopago = Column(Integer, ForeignKey("public.m_mediopagos.id"), nullable=False)
    id_periodicidad = Column(Integer, ForeignKey("public.m_periodicidad.id"), nullable=False)
    id_formula = Column(Integer, ForeignKey("public.m_formulaprestamo.id"), nullable=False)
    id_cobrador = Column(Integer, ForeignKey("public.md_usuarios.id_usuario"), nullable=True)
    id_moneda = Column(Integer, ForeignKey("public.m_moneda.id"), nullable=True)
    # ACTIVO / CANCELADO / RETANQUEADO
    id_estado = Column(String(20), nullable=False, default="ACTIVO")
    observacion = Column(String(250), nullable=True)
    fecha_mod = Column(DateTime, nullable=False, default=datetime.utcnow)
    logs = Column(JSON, nullable=True)

    cuotas = relationship(
        "CuotaPrestamo",
        back_populates="prestamo",
        cascade="all, delete-orphan",
        order_by="CuotaPrestamo.num_cuota"
    )
    caja = relationship("MCaja")
    banco = relationship("Banco")
    mediopago = relationship("MedioPago")
    periodicidad = relationship("Periodicidad")
    formula = relationship("FormulaPrestamo")
    cobrador = relationship("Usuario")
    moneda = relationship("Moneda")


class CuotaPrestamo(Base):
    """td_prestamos: cronograma de cuotas, mutable a proposito (ajuste de
    cuotas/mora reprograma aqui sin tocar el ledger de dinero - fase 2)."""

    __tablename__ = "td_prestamos"
    __table_args__ = {"schema": "public"}

    id_trans = Column(BigInteger, ForeignKey("public.t_prestamos.id_trans"), primary_key=True)
    linea = Column(Integer, primary_key=True)
    # Posicion logica ("cuota X de N") - nace igual a linea, puede divergir
    # despues de un ajuste que reemplace una fila.
    num_cuota = Column(Integer, nullable=False)
    # Denormalizado desde t_prestamos a proposito (mismo criterio anti-fuga
    # que p_carteraclientes/p_movimientocajas).
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    valor_cuota = Column(Numeric(14, 2), nullable=False)
    fec_venc = Column(Date, nullable=False)
    saldo_cuota = Column(Numeric(14, 2), nullable=False)
    # PENDIENTE / PARCIAL / PAGADA / ANULADA
    id_estado = Column(String(20), nullable=False, default="PENDIENTE")
    fecha_mod = Column(DateTime, nullable=False, default=datetime.utcnow)

    prestamo = relationship("Prestamo", back_populates="cuotas")
