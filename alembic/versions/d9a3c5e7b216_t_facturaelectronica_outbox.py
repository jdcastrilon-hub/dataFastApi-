"""t_facturaelectronica: cola de envio (outbox) y resultado de la factura electronica (N1)

Una fila por factura de venta que debe emitirse como factura electronica. Se inserta en la MISMA
transaccion de la venta (si la venta hace rollback no queda fila) y despues la toma quien envia
(intento inmediato del POS, tarea en segundo plano o el worker). No es un ledger `p_`: se escribe
desde el repository normal, no desde un procedimiento.

- `reference_code` = `{id_emp}-{codigo_unico}`: llave de idempotencia ante el proveedor.
- `estado`: PENDIENTE (por enviar o reintentar), ENVIANDO, VALIDADA, ERROR_DATOS (falta un dato o un
  codigo DIAN; no se envia hasta corregirlo), RECHAZADA (el proveedor/DIAN rechazo el contenido).
- El numero fiscal (`prefijo_fiscal` + `numero_fiscal`) y el CUFE llegan al validar; tambien se
  copian a la cabecera `t_facturas` (serie_docum / nro_docum) cuando el proveedor asigna el numero.
- `payload` / `respuesta` guardan lo enviado y lo recibido (auditoria y diagnostico).

Spec: docs/tecnica/specs/comercial/facturacion-electronica.md

Revision ID: d9a3c5e7b216
Revises: c7e9a2d5b184
Create Date: 2026-11-04 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'd9a3c5e7b216'
down_revision: Union[str, Sequence[str], None] = 'c7e9a2d5b184'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "t_facturaelectronica",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("id_emp", sa.Integer, nullable=False),
        sa.Column("id_trans", sa.BigInteger, nullable=False),
        sa.Column("id_proveedor", sa.Integer, nullable=False),
        sa.Column("reference_code", sa.String(60), nullable=False),
        sa.Column("estado", sa.String(15), nullable=False, server_default="PENDIENTE"),
        sa.Column("intentos", sa.Integer, nullable=False, server_default="0"),
        sa.Column("proximo_intento", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        # Momento en que alguien tomo la fila: si pasa mucho tiempo en ENVIANDO se asume que murio y se recupera
        sa.Column("enviando_desde", sa.DateTime, nullable=True),
        sa.Column("codigo_error", sa.String(30), nullable=True),
        sa.Column("ultimo_error", sa.Text, nullable=True),
        sa.Column("prefijo_fiscal", sa.String(10), nullable=True),
        sa.Column("numero_fiscal", sa.BigInteger, nullable=True),
        sa.Column("cufe", sa.String(200), nullable=True),
        sa.Column("qr_url", sa.Text, nullable=True),
        sa.Column("public_url", sa.Text, nullable=True),
        sa.Column("validada_en", sa.DateTime, nullable=True),
        sa.Column("errores_dian", postgresql.JSONB, nullable=True),
        sa.Column("total_proveedor", sa.Numeric(14, 2), nullable=True),
        sa.Column("diferencia_total", sa.Numeric(14, 2), nullable=True),
        sa.Column("payload", postgresql.JSONB, nullable=True),
        sa.Column("respuesta", postgresql.JSONB, nullable=True),
        sa.Column("creada_en", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("fecha_mod", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["id_emp", "id_trans"], ["t_facturas.id_emp", "t_facturas.id_trans"],
                                name="fk_t_facturaelectronica_factura"),
        sa.ForeignKeyConstraint(["id_proveedor"], ["m_proveedor_fe.id"], name="fk_t_facturaelectronica_proveedor"),
        # Una factura electronica por venta, y una referencia por empresa
        sa.UniqueConstraint("id_emp", "id_trans", name="ux_t_facturaelectronica_factura"),
        sa.UniqueConstraint("id_emp", "reference_code", name="ux_t_facturaelectronica_referencia"),
        sa.CheckConstraint(
            "estado IN ('PENDIENTE', 'ENVIANDO', 'VALIDADA', 'ERROR_DATOS', 'RECHAZADA')",
            name="ck_t_facturaelectronica_estado"),
        # Una factura validada siempre tiene su numero fiscal y su CUFE
        sa.CheckConstraint(
            "estado <> 'VALIDADA' OR (numero_fiscal IS NOT NULL AND cufe IS NOT NULL)",
            name="ck_t_facturaelectronica_validada"),
    )
    # Lo que consulta el bucle de envio: pendientes cuyo proximo intento ya llego
    op.create_index(
        "ix_t_facturaelectronica_pendientes", "t_facturaelectronica", ["proximo_intento"],
        postgresql_where=sa.text("estado = 'PENDIENTE'"))
    # Lo que consulta el monitor
    op.create_index("ix_t_facturaelectronica_monitor", "t_facturaelectronica", ["id_emp", "estado", "creada_en"])


def downgrade() -> None:
    op.drop_index("ix_t_facturaelectronica_monitor", table_name="t_facturaelectronica")
    op.drop_index("ix_t_facturaelectronica_pendientes", table_name="t_facturaelectronica")
    op.drop_table("t_facturaelectronica")
