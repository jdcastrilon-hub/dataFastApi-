"""indice de texto (pg_trgm) para el autocompletar de articulos

El buscador de articulos (find_codigoBarra_by_query) compara con ILIKE '%texto%' sobre cod_barra
y ref_barra. Un indice B-tree no sirve para "contiene", asi que Postgres revisaba fila por fila los
codigos de barras de TODAS las empresas. Medido 2026-12-17 con datos de prueba: 5.000 codigos 13-19 ms,
50.000 120-185 ms, 500.000 1-2 s; con indices GIN de trigramas un texto especifico baja a menos de 1 ms.

Los indices viven solo aqui (no se declaran en el modelo), como los demas indices del proyecto:
si se usa autogenerate, no dejar que proponga borrarlos.

Revision ID: f3a8c5d1b749
Revises: c7a1f4e9b260
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op


revision: str = "f3a8c5d1b749"
down_revision: Union[str, None] = "c7a1f4e9b260"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # pg_trgm viene con Postgres (contrib) y desde la version 13 la puede crear el dueno de la base
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_m_artxcodigobarra_cod_barra_trgm "
        "ON public.m_artxcodigobarra USING gin (cod_barra gin_trgm_ops)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_m_artxcodigobarra_ref_barra_trgm "
        "ON public.m_artxcodigobarra USING gin (ref_barra gin_trgm_ops)")


def downgrade() -> None:
    # La extension se deja: quitarla romperia cualquier otro indice que la use
    op.execute("DROP INDEX IF EXISTS public.ix_m_artxcodigobarra_cod_barra_trgm")
    op.execute("DROP INDEX IF EXISTS public.ix_m_artxcodigobarra_ref_barra_trgm")
