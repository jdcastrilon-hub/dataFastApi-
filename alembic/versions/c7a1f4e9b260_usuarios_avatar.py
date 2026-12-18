"""avatar (gato) que escoge cada usuario

Se guarda solo el codigo del gato ("naranja", "siames"...), no la imagen ni la ruta: los dibujos viven en
el frontend (public/avatares) y la lista de codigos validos en esquema_usuario.AvatarGato. NULL = no ha
escogido. Sin CHECK a proposito: agregar un gato nuevo no deberia exigir una migracion.

Revision ID: c7a1f4e9b260
Revises: a7e3c5f1b928
Create Date: 2026-12-18

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c7a1f4e9b260"
down_revision: Union[str, None] = "a7e3c5f1b928"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("md_usuarios", sa.Column("avatar", sa.String(20), nullable=True), schema="public")


def downgrade() -> None:
    op.drop_column("md_usuarios", "avatar", schema="public")
