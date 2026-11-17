"""t_facturaelectronica.payload: de JSONB a JSON para conservar el orden de los campos

JSONB reordena las llaves (las mas cortas primero, luego alfabetico), por eso el cuerpo enviado se veia con
"items" arriba del todo. JSON guarda el texto tal como se envio: cabecera, cliente y, al final, los items.
Las filas ya guardadas conservan el orden que ya tenian (JSONB no lo guarda); las nuevas salen en orden.

Revision ID: a3e6c8f1b947
Revises: f8c1d3a5b719
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a3e6c8f1b947'
down_revision: Union[str, Sequence[str], None] = 'f8c1d3a5b719'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.t_facturaelectronica ALTER COLUMN payload TYPE json USING payload::json")


def downgrade() -> None:
    op.execute("ALTER TABLE public.t_facturaelectronica ALTER COLUMN payload TYPE jsonb USING payload::jsonb")
