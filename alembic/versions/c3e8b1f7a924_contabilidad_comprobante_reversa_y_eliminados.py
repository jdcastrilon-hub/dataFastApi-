"""contabilidad: reversa por comprobante + constancia de comprobantes eliminados

Revision ID: c3e8b1f7a924
Revises: a7d2e9b4c615

Regla (usuario, 2026-11-20):
  * Periodo abierto  -> el comprobante se ELIMINA (se borra cabecera, lineas y partidas del ledger). El consecutivo
    queda con hueco; la constancia queda en t_comprobantecontable_eliminado.
  * Periodo cerrado  -> no se toca; un formulario de reversa crea un comprobante NORMAL con debitos y creditos
    invertidos y fecha en periodo abierto. Ese comprobante guarda en id_trans_reversado a cual reversa; la restriccion
    de unicidad impide reversar dos veces el mismo comprobante. "Activo / ya reversado" se deduce de ese vinculo.

Por eso desaparecen estado y motivo_anulacion de t_comprobantecontable.
Las tablas estan vacias; no hay datos que migrar.
Spec: docs/tecnica/specs/contabilidad/comprobante-manual.md
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'c3e8b1f7a924'
down_revision: Union[str, Sequence[str], None] = 'a7d2e9b4c615'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- fuera el estado: un comprobante existe o no existe
    op.execute("ALTER TABLE public.t_comprobantecontable DROP CONSTRAINT IF EXISTS ck_t_comprobantecontable_motivo")
    op.execute("ALTER TABLE public.t_comprobantecontable DROP CONSTRAINT IF EXISTS ck_t_comprobantecontable_estado")
    op.execute("ALTER TABLE public.t_comprobantecontable DROP COLUMN motivo_anulacion")
    op.execute("ALTER TABLE public.t_comprobantecontable DROP COLUMN estado")

    # --- vinculo de reversa: solo en el comprobante que reversa
    op.execute("ALTER TABLE public.t_comprobantecontable ADD COLUMN id_trans_reversado bigint")
    op.execute("""
        ALTER TABLE public.t_comprobantecontable
            ADD CONSTRAINT t_comprobantecontable_reversado_fkey FOREIGN KEY (id_emp, id_trans_reversado)
                REFERENCES public.t_comprobantecontable (id_emp, id_trans),
            ADD CONSTRAINT t_comprobantecontable_reversado_uniq UNIQUE (id_emp, id_trans_reversado),
            ADD CONSTRAINT ck_t_comprobantecontable_reversado CHECK (id_trans_reversado IS NULL OR id_trans_reversado <> id_trans)
    """)

    # --- constancia de los comprobantes eliminados (sobrevive al borrado; la escribe el repository en la misma transaccion)
    op.execute("""
        CREATE TABLE public.t_comprobantecontable_eliminado (
            id_eliminado       bigint GENERATED ALWAYS AS IDENTITY,
            id_emp             integer       NOT NULL,
            id_trans           bigint        NOT NULL,
            tipo_comprobante   varchar(4)    NOT NULL,
            nro_comprobante    integer       NOT NULL,
            fec_doc            date          NOT NULL,
            referencia         varchar(250),
            total              numeric(18,2) NOT NULL DEFAULT 0,
            fecha_registro     timestamp,
            usuario_registro   varchar(50),
            fecha_eliminacion  timestamp     NOT NULL DEFAULT now(),
            usuario_eliminacion varchar(50),
            motivo             varchar(250)  NOT NULL,
            lineas             jsonb         NOT NULL,
            CONSTRAINT t_comprobantecontable_eliminado_pkey PRIMARY KEY (id_eliminado),
            CONSTRAINT t_comprobantecontable_eliminado_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp)
        )
    """)
    op.execute("""
        CREATE INDEX ix_t_comprobantecontable_eliminado_nro
            ON public.t_comprobantecontable_eliminado (id_emp, tipo_comprobante, nro_comprobante)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE public.t_comprobantecontable_eliminado")
    op.execute("""
        ALTER TABLE public.t_comprobantecontable
            DROP CONSTRAINT ck_t_comprobantecontable_reversado,
            DROP CONSTRAINT t_comprobantecontable_reversado_uniq,
            DROP CONSTRAINT t_comprobantecontable_reversado_fkey
    """)
    op.execute("ALTER TABLE public.t_comprobantecontable DROP COLUMN id_trans_reversado")
    op.execute("ALTER TABLE public.t_comprobantecontable ADD COLUMN estado char(1) NOT NULL DEFAULT 'C'")
    op.execute("ALTER TABLE public.t_comprobantecontable ADD COLUMN motivo_anulacion varchar(250)")
    op.execute("ALTER TABLE public.t_comprobantecontable ADD CONSTRAINT ck_t_comprobantecontable_estado CHECK (estado IN ('C', 'A'))")
    op.execute("ALTER TABLE public.t_comprobantecontable ADD CONSTRAINT ck_t_comprobantecontable_motivo CHECK (estado <> 'A' OR motivo_anulacion IS NOT NULL)")
