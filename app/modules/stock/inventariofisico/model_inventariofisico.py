from sqlalchemy import (Column, Integer, SmallInteger, Sequence, String, BigInteger, DateTime, JSON,
                        Numeric, Boolean, ForeignKey)
from app.database import Base


# Sin relationship() entre estas tablas a proposito: el borrado en cascada lo hace la base
# (ON DELETE CASCADE) y las altas se arman en repository_inventariofisico con flush explicito,
# porque la asignacion referencia al alcance con una FK COMPUESTA (id_trans, id_subcategoria).

class InventarioFisico(Base):
    """Cabecera del inventario fisico (t_inventariofisico)."""
    __tablename__ = "t_inventariofisico"

    id_trans = Column(BigInteger, Sequence('id_transaccion'), primary_key=True, index=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)
    id_bodega = Column(Integer, ForeignKey("m_bodegas.id"), nullable=False)
    id_estado = Column(Integer, ForeignKey("public.m_estados.id"), nullable=False)
    documento = Column(String(10), nullable=False)
    nro_docum = Column(Integer, nullable=False)
    fecha_foto = Column(DateTime, nullable=False)
    tipo_alcance = Column(String(12), nullable=False)
    id_negocio = Column(Integer, ForeignKey("public.m_negocios.id"), nullable=True)
    incluir_sin_existencias = Column(Boolean, nullable=False, default=False)
    # Estado del DOCUMENTO (ABIERTO / CONTADO / CERRADO); id_estado es el estado de STOCK que se cuenta.
    estado_inventario = Column(String(10), nullable=False, default="ABIERTO")
    # Parametros copiados de m_confstock al iniciar (ver migracion c8f2a4d6e931)
    conteo_ciego = Column(Boolean, nullable=False, default=True)
    tolerancia_pct = Column(Numeric(5, 2), nullable=True)
    tolerancia_valor = Column(Numeric(18, 2), nullable=True)
    id_motivo_sobrante = Column(Integer, nullable=True)
    id_motivo_faltante = Column(Integer, nullable=True)
    id_trans_ajuste_sobrante = Column(BigInteger, nullable=True)
    id_trans_ajuste_faltante = Column(BigInteger, nullable=True)
    observacion = Column(String(250), nullable=True)
    vista = Column(String(16), nullable=False)
    fecha_mod = Column(DateTime, nullable=False)
    logs = Column(JSON, nullable=True)


class InventarioAlcance(Base):
    """Subcategorias que entran al inventario (alcance ya expandido)."""
    __tablename__ = "td_inventariofisico_alcance"

    id_trans = Column(BigInteger, ForeignKey("t_inventariofisico.id_trans"), primary_key=True)
    id_subcategoria = Column(Integer, ForeignKey("public.m_subcategorias.id"), primary_key=True)


class InventarioContador(Base):
    """Nombre de quien cuenta, agrupado en un equipo; un responsable por equipo digita el Excel."""
    __tablename__ = "td_inventariofisico_contador"

    id_trans = Column(BigInteger, ForeignKey("t_inventariofisico.id_trans"), primary_key=True)
    linea = Column(Integer, primary_key=True)
    nombre = Column(String(80), nullable=False)
    nro_equipo = Column(SmallInteger, nullable=False)
    es_responsable = Column(Boolean, nullable=False, default=False)


class InventarioAsignacion(Base):
    """Que equipo cuenta cada subcategoria (una sola fila por subcategoria)."""
    __tablename__ = "td_inventariofisico_asignacion"

    id_trans = Column(BigInteger, primary_key=True)
    id_subcategoria = Column(Integer, primary_key=True)
    nro_equipo = Column(SmallInteger, nullable=False)
