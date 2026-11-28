"""comercial: descuento por rol con marca activo/inactivo

Revision ID: b4d8f2a6c931
Revises: e7a3c9b5d216
Create Date: 2026-11-25 00:00:00.000000

La grilla "Descuento por rol" de Configuracion Comercial permite apagar el descuento de un rol sin
borrarlo ni perder su porcentaje. Un rol inactivo (o ausente de la grilla) ve bloqueado el campo
"Descuento" en venta directa y POS. Las filas existentes quedan activas (nadie pierde su descuento).
No cambia la regla del precio negociado de los servicios.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'b4d8f2a6c931'
down_revision = 'e7a3c9b5d216'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.m_confcomercial_dctoxrol ADD COLUMN activo boolean NOT NULL DEFAULT true")


def downgrade() -> None:
    op.execute("ALTER TABLE public.m_confcomercial_dctoxrol DROP COLUMN activo")
