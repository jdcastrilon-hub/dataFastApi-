"""t_fe_latido: latido del worker de facturacion electronica (N3)

El worker (proceso aparte, sin puerto) escribe aqui la hora de su ultimo ciclo; el monitor de la API la
lee para avisar "el worker no esta corriendo". Es la unica forma en que la API sabe si esta vivo, porque no
se hablan por HTTP: se comunican por la base de datos.

Spec: docs/tecnica/specs/comercial/facturacion-electronica.md

Revision ID: e5b7d9f1a328
Revises: d9a3c5e7b216
Create Date: 2026-11-05 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5b7d9f1a328'
down_revision: Union[str, Sequence[str], None] = 'd9a3c5e7b216'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "t_fe_latido",
        sa.Column("proceso", sa.String(30), primary_key=True),
        sa.Column("ultimo_ciclo", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("procesadas", sa.Integer, nullable=False, server_default="0"),
        sa.Column("host", sa.String(100), nullable=True),
        sa.Column("pid", sa.Integer, nullable=True),
    )


def downgrade() -> None:
    op.drop_table("t_fe_latido")
