"""caja_imp_base_sugerida

Revision ID: 45a59824d91c
Revises: 6f422bb134ac
Create Date: 2026-10-08 19:34:08.496277

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '45a59824d91c'
down_revision: Union[str, Sequence[str], None] = '6f422bb134ac'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Base (fondo) sugerida para abrir turno en esta caja. Solo precarga el campo
    # "Base" del formulario Abrir Turno - el cajero puede cambiarla, no se valida
    # contra este valor. Nullable: sin sugerencia el campo queda vacio como antes.
    op.execute("ALTER TABLE public.m_cajas ADD COLUMN imp_base_sugerida numeric(14,2)")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE public.m_cajas DROP COLUMN IF EXISTS imp_base_sugerida")
