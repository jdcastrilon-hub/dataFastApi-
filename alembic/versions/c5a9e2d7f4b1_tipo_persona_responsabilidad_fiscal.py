"""tipo de persona y responsabilidades fiscales del cliente (factura electronica, fase 2a)

1. `m_dian_catalogo`: nuevo tipo RESP_FISCAL con la tabla oficial de
   Factus (developers.factus.com.co/tablas-de-referencia, consultada 2026-10-27).
2. `m_personas.tipo_persona` (J juridica / N natural), NOT NULL DEFAULT 'N' para no
   romper los inserts que no la mandan (usuarios, carga-stock). Hasta hoy la
   pantalla deducia "juridica" del tipo de documento (NIT); se siembra con esa misma
   regla (NIT/NITE -> J) y a partir de ahora es un dato propio (una persona natural
   puede tener NIT).
3. `m_clientes_responsabilidad`: un cliente puede tener varias responsabilidades
   fiscales. Tabla hija con FK compuesta (tipo_dian, cod_dian) al catalogo (mismo
   patron de la fase 1). Sin `id_emp`: la empresa se resuelve por el cliente.

Spec: docs/tecnica/specs/comercial/facturacion-electronica.md

Revision ID: c5a9e2d7f4b1
Revises: b4f1c8a92e57
Create Date: 2026-10-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c5a9e2d7f4b1'
down_revision: Union[str, Sequence[str], None] = 'b4f1c8a92e57'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIPO = "RESP_FISCAL"

RESPONSABILIDADES = [
    ("O-13", "Gran contribuyente"),
    ("O-15", "Autorretenedor"),
    ("O-23", "Agente de retención de IVA"),
    ("O-47", "Régimen simple de tributación"),
    ("R-99-PN", "No responsable"),
]


def upgrade() -> None:
    catalogo = sa.table(
        "m_dian_catalogo",
        sa.column("tipo", sa.String), sa.column("codigo", sa.String), sa.column("nombre", sa.String),
    )
    op.bulk_insert(catalogo, [{"tipo": TIPO, "codigo": c, "nombre": n} for c, n in RESPONSABILIDADES])

    op.add_column("m_personas", sa.Column("tipo_persona", sa.String(1), nullable=False, server_default="N"))
    op.execute("""
        UPDATE m_personas p SET tipo_persona = 'J'
        FROM m_tipodocumentos t
        WHERE t.id = p.id_tipodoc AND t.cod_tipodoc IN ('NIT', 'NITE')
    """)
    op.create_check_constraint("ck_m_personas_tipo_persona", "m_personas", "tipo_persona IN ('J', 'N')")

    op.create_table(
        "m_clientes_responsabilidad",
        sa.Column("id_cliente", sa.Integer, nullable=False),
        sa.Column("cod_dian", sa.String(10), nullable=False),
        sa.Column("tipo_dian", sa.String(20), sa.Computed(f"'{TIPO}'::varchar", persisted=True)),
        sa.PrimaryKeyConstraint("id_cliente", "cod_dian", name="m_clientes_responsabilidad_pk"),
        sa.ForeignKeyConstraint(
            ["id_cliente"], ["m_clientes.id_cliente"],
            name="fk_m_clientes_resp_cliente", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tipo_dian", "cod_dian"], ["m_dian_catalogo.tipo", "m_dian_catalogo.codigo"],
            name="fk_m_clientes_resp_dian",
        ),
    )


def downgrade() -> None:
    op.drop_table("m_clientes_responsabilidad")
    op.drop_constraint("ck_m_personas_tipo_persona", "m_personas", type_="check")
    op.drop_column("m_personas", "tipo_persona")
    op.execute(f"DELETE FROM m_dian_catalogo WHERE tipo = '{TIPO}'")
