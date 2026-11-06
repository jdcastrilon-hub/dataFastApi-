"""proveedor de facturacion electronica y configuracion por empresa (R2)

1. `m_proveedor_fe`: catalogo GLOBAL (sin id_emp) de proveedores de facturacion
   electronica soportados: codigo, nombre y URLs base. Sembrado por migracion
   (hoy solo FACTUS); las capacidades del proveedor (si acepta numero o fecha,
   si responde sincrono) NO van aqui: describen lo que sabe hacer su adaptador
   en codigo y tendrian dos fuentes de verdad.
2. `m_facturacionelectronica`: configuracion por empresa (PK id_emp): proveedor,
   ambiente, interruptor `activo`, parametros y credenciales CIFRADAS
   (cryptography/Fernet, llave SECRETS_KEY del entorno).
3. `m_resoluciones.id_externo`: id del rango en el proveedor de la empresa
   (p. ej. `numbering_range_id` de Factus). La resolucion sigue siendo el
   registro legal neutro; solo este enlace cambia al cambiar de proveedor.

Spec: docs/tecnica/specs/comercial/facturacion-electronica.md

Revision ID: a9c4e7b1d352
Revises: f2b7c9d4e810
Create Date: 2026-11-03 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a9c4e7b1d352'
down_revision: Union[str, Sequence[str], None] = 'f2b7c9d4e810'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "m_proveedor_fe",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("codigo", sa.String(20), nullable=False),
        sa.Column("nombre", sa.String(60), nullable=False),
        sa.Column("url_sandbox", sa.String(200), nullable=False),
        sa.Column("url_produccion", sa.String(200), nullable=False),
        sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.UniqueConstraint("codigo", name="ux_m_proveedor_fe_codigo"),
    )
    proveedores = sa.table(
        "m_proveedor_fe",
        sa.column("codigo", sa.String), sa.column("nombre", sa.String),
        sa.column("url_sandbox", sa.String), sa.column("url_produccion", sa.String),
    )
    op.bulk_insert(proveedores, [{
        "codigo": "FACTUS",
        "nombre": "Factus",
        "url_sandbox": "https://api-sandbox.factus.com.co",
        "url_produccion": "https://api.factus.com.co",
    }])

    op.create_table(
        "m_facturacionelectronica",
        sa.Column("id_emp", sa.Integer, primary_key=True),
        sa.Column("id_proveedor", sa.Integer, nullable=False),
        # Interruptor: solo las empresas activas generan facturas electronicas
        sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("ambiente", sa.String(12), nullable=False, server_default="SANDBOX"),
        # JSON cifrado (client_id, client_secret, usuario, password); nunca en claro
        sa.Column("credenciales", sa.Text, nullable=True),
        sa.Column("enviar_email", sa.Boolean, nullable=False, server_default=sa.text("true")),
        # Tiempo maximo del intento inmediato en POS antes de imprimir el ticket provisional
        sa.Column("timeout_pos_seg", sa.Integer, nullable=False, server_default="8"),
        sa.Column("fecha_mod", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("logs", sa.JSON, nullable=True),
        sa.ForeignKeyConstraint(["id_emp"], ["md_empresas.id_emp"], name="fk_m_facturacionelectronica_empresa"),
        sa.ForeignKeyConstraint(["id_proveedor"], ["m_proveedor_fe.id"], name="fk_m_facturacionelectronica_proveedor"),
        sa.CheckConstraint("ambiente IN ('SANDBOX', 'PRODUCCION')", name="ck_m_facturacionelectronica_ambiente"),
        sa.CheckConstraint("timeout_pos_seg BETWEEN 1 AND 60", name="ck_m_facturacionelectronica_timeout"),
    )

    op.add_column("m_resoluciones", sa.Column("id_externo", sa.String(50), nullable=True))
    # Un mismo rango del proveedor no puede respaldar dos resoluciones de la empresa
    op.create_index(
        "ux_m_resoluciones_id_externo", "m_resoluciones", ["id_emp", "id_externo"],
        unique=True, postgresql_where=sa.text("id_externo IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ux_m_resoluciones_id_externo", table_name="m_resoluciones")
    op.drop_column("m_resoluciones", "id_externo")
    op.drop_table("m_facturacionelectronica")
    op.drop_table("m_proveedor_fe")
