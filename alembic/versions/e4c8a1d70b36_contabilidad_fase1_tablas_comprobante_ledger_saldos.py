"""contabilidad fase 1a: tablas del comprobante, ledger p_contable y saldos

Revision ID: e4c8a1d70b36
Revises: 9c2e4b7d5a13

Spec: docs/tecnica/specs/contabilidad/comprobante-manual.md (§5, §10 paso 1a) y modelo-contable.md.

SOLO TABLAS. No crea triggers ni procedimientos (paso 1b), ni pantallas.

  t_comprobantecontable / td_comprobantecontable   documento editable (cabecera y lineas) del comprobante manual
  p_contable                                       LEDGER: una fila por partida, particionado por anio (fec_doc)
  s_saldocontable, s_saldocontable_cc,
  s_saldocontable_tit                              SALDOS (los mantendran triggers; la app no los escribe)

No se crea s_asiento (resumen por asiento): no tiene consumidor todavia; se agrega cuando exista un libro diario general.

Decisiones de diseno que quedan en el esquema
  * Todas las FK entre maestros y movimiento son COMPUESTAS (id_emp, id): una linea no puede apuntar a una cuenta,
    tercero, centro de costo o negocio de otra empresa. Para poder hacerlo con negocio hay que darle a m_negocios la
    restriccion UNIQUE (id_emp, id) (cambio aditivo, no toca datos); lo mismo para m_sucursales.
  * p_contable se particiona por RANGO DE id_periodo (aaaamm; un tramo por anio, 2025-2030 mas una particion por
    defecto de seguridad), porque casi todas las consultas del modulo (balance, saldos, cierre) filtran por periodo.
    La llave de particion debe estar en la PK, y una columna generada no puede ser llave de particion, por eso
    id_periodo es una columna normal con una CHECK que la obliga a coincidir con fec_doc. Verificado en PostgreSQL 15:
    los triggers por lote con tabla de transicion funcionan sobre la tabla particionada.
  * p_contable.impacto identifica CUAL de los INSERT de la transaccion genero la partida (equivale a p_stock.serie,
    valores 'Imp','Imp2'). Cada INSERT numera sus lineas desde 1, por eso forma parte de la PK; y sirve para
    sectorizar los SELECT (leer solo el bloque de IVA, de cartera, de costo...) sin ir a preguntar que es cada linea.
  * En las llaves de los saldos una dimension sin valor se guarda como 0 (convencion del proyecto), sin FK.
  * t_comprobantecontable NO tiene columnas de reversa: reversar es hacer otro comprobante normal (ver spec §3).
  * td_comprobantecontable lleva un seguro en la base: una linea tiene debito O credito (nunca ambos ni ninguno).
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e4c8a1d70b36'
down_revision: Union[str, Sequence[str], None] = '9c2e4b7d5a13'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ANIOS = range(2025, 2031)


def upgrade() -> None:
    # ------------------------------------------------------------------ prerrequisito: UNIQUE (id_emp, id)
    op.execute("ALTER TABLE public.m_negocios ADD CONSTRAINT m_negocios_emp_id UNIQUE (id_emp, id)")
    op.execute("ALTER TABLE public.m_sucursales ADD CONSTRAINT m_sucursales_emp_id UNIQUE (id_emp, id)")

    # ------------------------------------------------------------------ cabecera del comprobante
    op.execute("""
        CREATE TABLE public.t_comprobantecontable (
            id_trans             bigint        NOT NULL DEFAULT nextval('public.id_transaccion'::regclass),
            id_emp               integer       NOT NULL,
            id_tipocomprobante   integer       NOT NULL,
            tipo_comprobante     varchar(4)    NOT NULL,
            nro_comprobante      integer       NOT NULL,
            fec_doc              date          NOT NULL,
            concepto             varchar(250)  NOT NULL,
            referencia           varchar(100),
            estado               char(1)       NOT NULL DEFAULT 'C',
            motivo_anulacion     varchar(250),
            total                numeric(18,2) NOT NULL DEFAULT 0,
            usuario_mod          varchar(50),
            fecha_mod            timestamp     NOT NULL DEFAULT now(),
            logs                 json,
            CONSTRAINT t_comprobantecontable_pkey PRIMARY KEY (id_trans),
            CONSTRAINT t_comprobantecontable_emp_trans UNIQUE (id_emp, id_trans),
            CONSTRAINT t_comprobantecontable_nro UNIQUE (id_emp, tipo_comprobante, nro_comprobante),
            CONSTRAINT t_comprobantecontable_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT t_comprobantecontable_tipo_fkey FOREIGN KEY (id_emp, id_tipocomprobante)
                REFERENCES public.m_tipocomprobante (id_emp, id),
            CONSTRAINT ck_t_comprobantecontable_estado CHECK (estado IN ('C', 'A')),
            CONSTRAINT ck_t_comprobantecontable_motivo CHECK (estado <> 'A' OR motivo_anulacion IS NOT NULL),
            CONSTRAINT ck_t_comprobantecontable_total CHECK (total >= 0),
            CONSTRAINT ck_t_comprobantecontable_nro_pos CHECK (nro_comprobante > 0)
        )
    """)
    op.execute("CREATE INDEX ix_t_comprobantecontable_fecha ON public.t_comprobantecontable (id_emp, fec_doc DESC)")

    # ------------------------------------------------------------------ lineas del comprobante
    op.execute("""
        CREATE TABLE public.td_comprobantecontable (
            id_trans         bigint        NOT NULL,
            linea            integer       NOT NULL,
            id_emp           integer       NOT NULL,
            id_cuenta        integer       NOT NULL,
            id_persona       integer,
            id_centro_costo  integer,
            id_negocio       integer,
            documento        varchar(16),
            nro_docum        integer,
            serie_docum      varchar(8),
            documento_ref    varchar(16),
            nro_ref          integer,
            serie_ref        varchar(8),
            fec_venc         date,
            detalle          varchar(250),
            debito           numeric(18,2) NOT NULL DEFAULT 0,
            credito          numeric(18,2) NOT NULL DEFAULT 0,
            CONSTRAINT td_comprobantecontable_pkey PRIMARY KEY (id_trans, linea),
            CONSTRAINT td_comprobantecontable_cab_fkey FOREIGN KEY (id_emp, id_trans)
                REFERENCES public.t_comprobantecontable (id_emp, id_trans) ON DELETE CASCADE,
            CONSTRAINT td_comprobantecontable_cuenta_fkey FOREIGN KEY (id_emp, id_cuenta)
                REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT td_comprobantecontable_persona_fkey FOREIGN KEY (id_emp, id_persona)
                REFERENCES public.m_personas (id_emp, id_persona),
            CONSTRAINT td_comprobantecontable_cc_fkey FOREIGN KEY (id_emp, id_centro_costo)
                REFERENCES public.m_centrocosto (id_emp, id),
            CONSTRAINT td_comprobantecontable_negocio_fkey FOREIGN KEY (id_emp, id_negocio)
                REFERENCES public.m_negocios (id_emp, id),
            -- Seguro en la base (no es una regla de usuario): una linea tiene debito O credito
            CONSTRAINT ck_td_comprobantecontable_valores CHECK (
                debito >= 0 AND credito >= 0 AND (debito = 0 OR credito = 0) AND (debito + credito) > 0),
            CONSTRAINT ck_td_comprobantecontable_linea CHECK (linea > 0)
        )
    """)
    op.execute("CREATE INDEX ix_td_comprobantecontable_cuenta ON public.td_comprobantecontable (id_emp, id_cuenta)")
    op.execute("CREATE INDEX ix_td_comprobantecontable_persona ON public.td_comprobantecontable (id_emp, id_persona) WHERE id_persona IS NOT NULL")

    # ------------------------------------------------------------------ LEDGER p_contable (particionado por fec_doc)
    op.execute("""
        CREATE TABLE public.p_contable (
            id_trans          bigint        NOT NULL,
            impacto           varchar(10)   NOT NULL,
            linea             integer       NOT NULL,
            id_periodo        integer       NOT NULL,
            fec_doc           date          NOT NULL,
            id_emp            integer       NOT NULL,
            tipo_comprobante  varchar(4)    NOT NULL,
            nro_comprobante   integer       NOT NULL,
            documento         varchar(16)   NOT NULL,
            nro_docum         integer       NOT NULL,
            serie_docum       varchar(8),
            id_cuenta         integer       NOT NULL,
            signo             smallint      NOT NULL,
            importe           numeric(18,2) NOT NULL,
            id_persona        integer,
            id_centro_costo   integer,
            id_negocio        integer,
            id_sucursal       integer,
            documento_ref     varchar(16),
            nro_ref           integer,
            serie_ref         varchar(8),
            fec_venc          date,
            analiza_doc       boolean       NOT NULL DEFAULT false,
            documento_aplica  varchar(16) GENERATED ALWAYS AS (COALESCE(documento_ref, documento)) STORED,
            nro_aplica        integer     GENERATED ALWAYS AS (COALESCE(nro_ref, nro_docum)) STORED,
            detalle           varchar(250),
            tipo_mov          varchar(10)   NOT NULL DEFAULT 'RESUMEN',
            vista             varchar(16)   NOT NULL DEFAULT 'Manual',
            usuario_mod       varchar(50),
            fecha_mod         timestamp     NOT NULL DEFAULT now(),
            CONSTRAINT p_contable_pk PRIMARY KEY (id_trans, impacto, linea, id_periodo),
            CONSTRAINT p_contable_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT p_contable_cuenta_fkey FOREIGN KEY (id_emp, id_cuenta)
                REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT p_contable_persona_fkey FOREIGN KEY (id_emp, id_persona)
                REFERENCES public.m_personas (id_emp, id_persona),
            CONSTRAINT p_contable_cc_fkey FOREIGN KEY (id_emp, id_centro_costo)
                REFERENCES public.m_centrocosto (id_emp, id),
            CONSTRAINT p_contable_negocio_fkey FOREIGN KEY (id_emp, id_negocio)
                REFERENCES public.m_negocios (id_emp, id),
            CONSTRAINT p_contable_sucursal_fkey FOREIGN KEY (id_emp, id_sucursal)
                REFERENCES public.m_sucursales (id_emp, id),
            CONSTRAINT ck_p_contable_signo CHECK (signo IN (1, -1)),
            CONSTRAINT ck_p_contable_importe CHECK (importe > 0),
            CONSTRAINT ck_p_contable_tipo_mov CHECK (tipo_mov IN ('RESUMEN', 'APERTURA', 'CIERRE')),
            CONSTRAINT ck_p_contable_periodo CHECK (
                id_periodo = EXTRACT(YEAR FROM fec_doc)::int * 100 + EXTRACT(MONTH FROM fec_doc)::int)
        ) PARTITION BY RANGE (id_periodo)
    """)
    for anio in ANIOS:
        op.execute(
            f"CREATE TABLE public.p_contable_{anio} PARTITION OF public.p_contable "
            f"FOR VALUES FROM ({anio}01) TO ({anio + 1}01)")
    # Red de seguridad: una fecha fuera de los anios creados no falla con un error oscuro, cae aqui y se detecta
    op.execute("CREATE TABLE public.p_contable_default PARTITION OF public.p_contable DEFAULT")

    op.execute("CREATE INDEX ix_p_contable_periodo_cuenta ON public.p_contable (id_emp, id_periodo, id_cuenta)")
    # (id_trans) ya queda cubierto por la PK, que empieza por id_trans; no hace falta otro indice
    op.execute("CREATE INDEX ix_p_contable_comprobante ON public.p_contable (id_emp, tipo_comprobante, nro_comprobante)")
    op.execute("CREATE INDEX ix_p_contable_tercero ON public.p_contable (id_emp, id_persona, id_cuenta) WHERE id_persona IS NOT NULL")
    op.execute("""
        CREATE INDEX ix_p_contable_documento ON public.p_contable
            (id_emp, id_cuenta, id_persona, documento_aplica, nro_aplica) WHERE analiza_doc
    """)

    # ------------------------------------------------------------------ SALDOS (los mantendran triggers en el paso 1b)
    op.execute("""
        CREATE TABLE public.s_saldocontable (
            id_emp      integer       NOT NULL,
            id_periodo  integer       NOT NULL,
            id_cuenta   integer       NOT NULL,
            id_negocio  integer       NOT NULL DEFAULT 0,
            tipo_mov    varchar(10)   NOT NULL DEFAULT 'RESUMEN',
            debito      numeric(18,2) NOT NULL DEFAULT 0,
            credito     numeric(18,2) NOT NULL DEFAULT 0,
            fecha_mod   timestamp     NOT NULL DEFAULT now(),
            CONSTRAINT s_saldocontable_pk PRIMARY KEY (id_emp, id_periodo, id_cuenta, id_negocio, tipo_mov),
            CONSTRAINT s_saldocontable_cuenta_fkey FOREIGN KEY (id_emp, id_cuenta)
                REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT ck_s_saldocontable_tipo_mov CHECK (tipo_mov IN ('RESUMEN', 'APERTURA', 'CIERRE'))
        )
    """)
    op.execute("""
        CREATE TABLE public.s_saldocontable_cc (
            id_emp           integer       NOT NULL,
            id_periodo       integer       NOT NULL,
            id_cuenta        integer       NOT NULL,
            id_negocio       integer       NOT NULL DEFAULT 0,
            id_centro_costo  integer       NOT NULL DEFAULT 0,
            tipo_mov         varchar(10)   NOT NULL DEFAULT 'RESUMEN',
            debito           numeric(18,2) NOT NULL DEFAULT 0,
            credito          numeric(18,2) NOT NULL DEFAULT 0,
            fecha_mod        timestamp     NOT NULL DEFAULT now(),
            CONSTRAINT s_saldocontable_cc_pk PRIMARY KEY (id_emp, id_periodo, id_cuenta, id_negocio, id_centro_costo, tipo_mov),
            CONSTRAINT s_saldocontable_cc_cuenta_fkey FOREIGN KEY (id_emp, id_cuenta)
                REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT ck_s_saldocontable_cc_tipo_mov CHECK (tipo_mov IN ('RESUMEN', 'APERTURA', 'CIERRE'))
        )
    """)
    op.execute("""
        CREATE TABLE public.s_saldocontable_tit (
            id_emp      integer       NOT NULL,
            id_periodo  integer       NOT NULL,
            id_cuenta   integer       NOT NULL,
            id_persona  integer       NOT NULL,
            tipo_mov    varchar(10)   NOT NULL DEFAULT 'RESUMEN',
            debito      numeric(18,2) NOT NULL DEFAULT 0,
            credito     numeric(18,2) NOT NULL DEFAULT 0,
            fecha_mod   timestamp     NOT NULL DEFAULT now(),
            CONSTRAINT s_saldocontable_tit_pk PRIMARY KEY (id_emp, id_periodo, id_cuenta, id_persona, tipo_mov),
            CONSTRAINT s_saldocontable_tit_cuenta_fkey FOREIGN KEY (id_emp, id_cuenta)
                REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT s_saldocontable_tit_persona_fkey FOREIGN KEY (id_emp, id_persona)
                REFERENCES public.m_personas (id_emp, id_persona),
            CONSTRAINT ck_s_saldocontable_tit_tipo_mov CHECK (tipo_mov IN ('RESUMEN', 'APERTURA', 'CIERRE'))
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE public.s_saldocontable_tit")
    op.execute("DROP TABLE public.s_saldocontable_cc")
    op.execute("DROP TABLE public.s_saldocontable")
    op.execute("DROP TABLE public.p_contable")          # elimina tambien sus particiones
    op.execute("DROP TABLE public.td_comprobantecontable")
    op.execute("DROP TABLE public.t_comprobantecontable")
    op.execute("ALTER TABLE public.m_sucursales DROP CONSTRAINT m_sucursales_emp_id")
    op.execute("ALTER TABLE public.m_negocios DROP CONSTRAINT m_negocios_emp_id")
