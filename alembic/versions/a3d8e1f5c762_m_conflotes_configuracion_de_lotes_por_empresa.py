"""m_conflotes: configuracion de lotes en la venta, por empresa (modo de seleccion + semaforo de vencimiento)

Revision ID: a3d8e1f5c762
Revises: e7c1f4a8b653
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a3d8e1f5c762'
down_revision: Union[str, Sequence[str], None] = 'e7c1f4a8b653'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Una fila por empresa (singleton). Sin fila = valores por defecto (modo 'manual',
    # semaforo 30/3 dias), asi que no hace falta sembrar las empresas existentes.
    #   verde    : vence en MAS de dias_amarillo dias
    #   amarillo : vence en dias_amarillo dias o menos (y mas de dias_rojo)
    #   rojo     : vence en dias_rojo dias o menos
    #   vencido  : fecha de vencimiento anterior a hoy (la venta se bloquea)
    op.execute("""
        CREATE TABLE public.m_conflotes (
            id_emp          integer      NOT NULL,
            lote_modo       varchar(10)  NOT NULL DEFAULT 'manual',
            dias_amarillo   integer      NOT NULL DEFAULT 30,
            dias_rojo       integer      NOT NULL DEFAULT 3,
            color_verde     varchar(7)   NOT NULL DEFAULT '#2E7D32',
            color_amarillo  varchar(7)   NOT NULL DEFAULT '#F9A825',
            color_rojo      varchar(7)   NOT NULL DEFAULT '#C62828',
            color_vencido   varchar(7)   NOT NULL DEFAULT '#6A1B9A',
            fecha_mod       timestamp    NOT NULL DEFAULT now(),
            logs            json,
            CONSTRAINT m_conflotes_pkey PRIMARY KEY (id_emp),
            CONSTRAINT m_conflotes_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT ck_m_conflotes_modo CHECK (lote_modo IN ('manual', 'sugerido')),
            CONSTRAINT ck_m_conflotes_dias CHECK (dias_rojo >= 0 AND dias_amarillo > dias_rojo),
            CONSTRAINT ck_m_conflotes_color_verde CHECK (color_verde ~ '^#[0-9A-Fa-f]{6}$'),
            CONSTRAINT ck_m_conflotes_color_amarillo CHECK (color_amarillo ~ '^#[0-9A-Fa-f]{6}$'),
            CONSTRAINT ck_m_conflotes_color_rojo CHECK (color_rojo ~ '^#[0-9A-Fa-f]{6}$'),
            CONSTRAINT ck_m_conflotes_color_vencido CHECK (color_vencido ~ '^#[0-9A-Fa-f]{6}$')
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE public.m_conflotes")
