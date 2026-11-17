"""m_confstock: configuracion del modulo de Stock por empresa (general + inventario fisico)

Revision ID: b4e9c2a7d513
Revises: a7d3f1b9c264

Una fila por empresa (singleton), dos bloques:
  General              : maneja_lotes, id_estado_default
  Inventario fisico    : columnas con prefijo inv_ (las usara el modulo de Inventario Fisico)

maneja_lotes es el interruptor del sistema para la empresa: apagado, la UI de lotes
(pestana Lotes de Configuracion Comercial, etc.) no se muestra. NO reemplaza a
m_articulos.maneja_lote (por articulo) ni a m_conflotes (semaforo/modo de venta).

Sin fila = valores por defecto (maneja_lotes=false). Por eso se siembran las empresas
EXISTENTES: maneja_lotes arranca en true si la empresa ya tiene algun articulo con
maneja_lote, para que ninguna pierda de golpe su pantalla de lotes.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'b4e9c2a7d513'
down_revision: Union[str, Sequence[str], None] = 'a7d3f1b9c264'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.m_confstock (
            id_emp                  integer       NOT NULL,
            -- General
            maneja_lotes            boolean       NOT NULL DEFAULT false,
            id_estado_default       integer,
            -- Inventario fisico (inv_)
            inv_conteo_ciego        boolean       NOT NULL DEFAULT true,
            inv_tolerancia_pct      numeric(5,2),
            inv_tolerancia_valor    numeric(18,2),
            inv_id_motivo_sobrante  integer,
            inv_id_motivo_faltante  integer,
            fecha_mod               timestamp     NOT NULL DEFAULT now(),
            logs                    json,
            CONSTRAINT m_confstock_pkey PRIMARY KEY (id_emp),
            CONSTRAINT m_confstock_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT m_confstock_estado_fkey FOREIGN KEY (id_estado_default) REFERENCES public.m_estados (id),
            CONSTRAINT m_confstock_motivo_sobrante_fkey FOREIGN KEY (inv_id_motivo_sobrante) REFERENCES public.m_motivoajuste (id),
            CONSTRAINT m_confstock_motivo_faltante_fkey FOREIGN KEY (inv_id_motivo_faltante) REFERENCES public.m_motivoajuste (id),
            CONSTRAINT ck_m_confstock_tol_pct CHECK (inv_tolerancia_pct IS NULL OR (inv_tolerancia_pct >= 0 AND inv_tolerancia_pct <= 100)),
            CONSTRAINT ck_m_confstock_tol_valor CHECK (inv_tolerancia_valor IS NULL OR inv_tolerancia_valor >= 0)
        )
    """)

    # Empresas existentes: maneja_lotes segun los datos actuales (ver docstring).
    op.execute("""
        INSERT INTO public.m_confstock (id_emp, maneja_lotes)
        SELECT e.id_emp,
               EXISTS (SELECT 1 FROM public.m_articulos a
                       WHERE a.id_emp = e.id_emp AND a.maneja_lote = true)
        FROM public.md_empresas e
    """)


def downgrade() -> None:
    op.execute("DROP TABLE public.m_confstock")
