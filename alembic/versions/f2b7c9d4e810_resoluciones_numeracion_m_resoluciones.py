"""resoluciones y numeracion de documentos de venta (R1)

La resolucion (autorizacion de numeracion: prefijo, rango, vigencia) pasa a ser la
dueña del consecutivo, en vez del tipo de documento + md_numeradores. Es el registro
legal que no depende del proveedor de facturacion electronica.

1. `m_resoluciones`: una por (empresa, clase, prefijo). `ultimo_numero` es el
   consecutivo; se toma con un UPDATE ... RETURNING dentro de la transaccion de la
   venta (sin commit intermedio, sin huecos). Sin datos legales funciona como
   numeracion interna (prefijo + contador sin tope), que es lo que existia.
2. `id_resolucion` en `m_documventas` (obligatoria), `t_facturas` y `t_notafactura`
   (trazabilidad: que resolucion autorizo el documento).
3. Datos: una resolucion por (empresa, clase, serie) con `ultimo_numero` = el mayor
   entre los contadores de md_numeradores del grupo y el maximo nro_docum emitido
   (asi Contado y Credito con la misma serie dejan de tener contadores separados).
4. Indice unico (id_emp, serie_docum, nro_docum) en t_facturas y t_notafactura
   como red de seguridad contra duplicados.

md_numeradores no se toca: sigue sirviendo al resto de modulos. Los codigos de
ventas y notas quedan sin uso (el downgrade los devuelve al valor de la resolucion).

Spec: docs/tecnica/specs/comercial/resoluciones-numeracion.md

Revision ID: f2b7c9d4e810
Revises: c5a9e2d7f4b1
Create Date: 2026-11-03 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2b7c9d4e810'
down_revision: Union[str, Sequence[str], None] = 'c5a9e2d7f4b1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LEGALES_NULOS = (
    "nro_resolucion IS NULL AND fecha_resolucion IS NULL AND vigencia_desde IS NULL "
    "AND vigencia_hasta IS NULL AND rango_desde IS NULL AND rango_hasta IS NULL"
)
LEGALES_COMPLETOS = (
    "nro_resolucion IS NOT NULL AND fecha_resolucion IS NOT NULL AND vigencia_desde IS NOT NULL "
    "AND vigencia_hasta IS NOT NULL AND rango_desde IS NOT NULL AND rango_hasta IS NOT NULL"
)


def upgrade() -> None:
    op.create_table(
        "m_resoluciones",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("id_emp", sa.Integer, nullable=False),
        # NULL = vale para toda la empresa; con valor, solo para esa sucursal
        sa.Column("id_sucursal", sa.Integer, nullable=True),
        sa.Column("clase_docum", sa.String(20), nullable=False),
        sa.Column("prefijo", sa.String(8), nullable=False),
        sa.Column("nro_resolucion", sa.String(30), nullable=True),
        sa.Column("fecha_resolucion", sa.Date, nullable=True),
        sa.Column("vigencia_desde", sa.Date, nullable=True),
        sa.Column("vigencia_hasta", sa.Date, nullable=True),
        sa.Column("rango_desde", sa.Integer, nullable=True),
        sa.Column("rango_hasta", sa.Integer, nullable=True),
        sa.Column("ultimo_numero", sa.Integer, nullable=False, server_default="0"),
        sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("fecha_mod", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("logs", sa.JSON, nullable=True),
        sa.ForeignKeyConstraint(["id_emp"], ["md_empresas.id_emp"], name="fk_m_resoluciones_empresa"),
        sa.ForeignKeyConstraint(["id_sucursal"], ["m_sucursales.id"], name="fk_m_resoluciones_sucursal"),
        sa.CheckConstraint(
            "clase_docum IN ('Factura', 'NotaCredito', 'NotaDebito')", name="ck_m_resoluciones_clase"),
        sa.CheckConstraint("length(trim(prefijo)) > 0", name="ck_m_resoluciones_prefijo"),
        sa.CheckConstraint("ultimo_numero >= 0", name="ck_m_resoluciones_ultimo_numero"),
        # Factura: datos legales todos o ninguno; notas: ninguno
        sa.CheckConstraint(
            f"(clase_docum = 'Factura' AND (({LEGALES_NULOS}) OR ({LEGALES_COMPLETOS}))) "
            f"OR (clase_docum <> 'Factura' AND {LEGALES_NULOS})",
            name="ck_m_resoluciones_legales"),
        sa.CheckConstraint(
            "(rango_desde IS NULL OR (rango_desde > 0 AND rango_hasta >= rango_desde "
            "AND ultimo_numero >= rango_desde - 1 AND ultimo_numero <= rango_hasta)) "
            "AND (vigencia_desde IS NULL OR vigencia_hasta >= vigencia_desde)",
            name="ck_m_resoluciones_rangos"),
    )
    op.create_index("ix_m_resoluciones_emp", "m_resoluciones", ["id_emp", "clase_docum", "activo"])

    for tabla in ("m_documventas", "t_facturas", "t_notafactura"):
        op.add_column(tabla, sa.Column("id_resolucion", sa.Integer, nullable=True))

    # Una resolucion por (empresa, clase, serie). Si la serie se usa en una sola
    # sucursal queda ligada a ella; si en varias, vale para toda la empresa.
    op.execute("""
        INSERT INTO m_resoluciones
            (id_emp, id_sucursal, clase_docum, prefijo, ultimo_numero, activo, fecha_mod, logs)
        SELECT g.id_emp,
               CASE WHEN g.n_sucursales = 1 THEN g.id_sucursal END,
               g.clase_docum,
               g.serie_docum,
               GREATEST(
                   COALESCE((SELECT MAX(n.ultimo_valor)
                             FROM md_numeradores n
                             JOIN m_documventas d2 ON d2.id_emp = n.id_emp AND d2.secuencia = n.codigo
                             WHERE d2.id_emp = g.id_emp AND d2.clase_docum = g.clase_docum
                               AND d2.serie_docum = g.serie_docum), 0),
                   COALESCE((SELECT MAX(f.nro_docum) FROM t_facturas f
                             WHERE g.clase_docum = 'Factura'
                               AND f.id_emp = g.id_emp AND f.serie_docum = g.serie_docum), 0),
                   COALESCE((SELECT MAX(nf.nro_docum) FROM t_notafactura nf
                             WHERE g.clase_docum <> 'Factura'
                               AND nf.id_emp = g.id_emp AND nf.serie_docum = g.serie_docum), 0)
               ),
               true, now(), '[]'::json
        FROM (SELECT id_emp, clase_docum, serie_docum,
                     MIN(id_sucursal_emp) AS id_sucursal,
                     COUNT(DISTINCT id_sucursal_emp) AS n_sucursales
              FROM m_documventas
              GROUP BY id_emp, clase_docum, serie_docum) g
    """)

    op.execute("""
        UPDATE m_documventas d SET id_resolucion = r.id
        FROM m_resoluciones r
        WHERE r.id_emp = d.id_emp AND r.clase_docum = d.clase_docum AND r.prefijo = d.serie_docum
    """)
    op.execute("""
        UPDATE t_facturas f SET id_resolucion = r.id
        FROM m_resoluciones r
        WHERE r.id_emp = f.id_emp AND r.clase_docum = 'Factura' AND r.prefijo = f.serie_docum
    """)
    op.execute("""
        UPDATE t_notafactura n SET id_resolucion = r.id
        FROM m_resoluciones r
        WHERE r.id_emp = n.id_emp AND r.prefijo = n.serie_docum
          AND r.clase_docum = CASE WHEN n.documento = 'Nota Debito' THEN 'NotaDebito' ELSE 'NotaCredito' END
    """)

    op.alter_column("m_documventas", "id_resolucion", nullable=False)
    for tabla in ("m_documventas", "t_facturas", "t_notafactura"):
        op.create_foreign_key(
            f"fk_{tabla}_resolucion", tabla, "m_resoluciones", ["id_resolucion"], ["id"])

    # Red de seguridad contra duplicados: se comprueba antes para dar un mensaje claro.
    conn = op.get_bind()
    for tabla in ("t_facturas", "t_notafactura"):
        duplicados = conn.execute(sa.text(f"""
            SELECT id_emp, serie_docum, nro_docum, COUNT(*) FROM {tabla}
            GROUP BY id_emp, serie_docum, nro_docum HAVING COUNT(*) > 1
        """)).fetchall()
        if duplicados:
            raise RuntimeError(f"{tabla} tiene (id_emp, serie_docum, nro_docum) duplicados: {duplicados}")
        op.create_index(
            f"ux_{tabla}_serie_nro", tabla, ["id_emp", "serie_docum", "nro_docum"], unique=True)


def downgrade() -> None:
    # Devuelve a md_numeradores el consecutivo que llevaba la resolucion, para que
    # el codigo anterior no repita numeros.
    op.execute("""
        INSERT INTO md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo)
        SELECT d.id_emp, d.secuencia, r.ultimo_numero, true
        FROM m_documventas d JOIN m_resoluciones r ON r.id = d.id_resolucion
        ON CONFLICT (id_emp, codigo) DO UPDATE
            SET ultimo_valor = GREATEST(md_numeradores.ultimo_valor, EXCLUDED.ultimo_valor)
    """)
    for tabla in ("t_notafactura", "t_facturas"):
        op.drop_index(f"ux_{tabla}_serie_nro", table_name=tabla)
    for tabla in ("t_notafactura", "t_facturas", "m_documventas"):
        op.drop_constraint(f"fk_{tabla}_resolucion", tabla, type_="foreignkey")
        op.drop_column(tabla, "id_resolucion")
    op.drop_index("ix_m_resoluciones_emp", table_name="m_resoluciones")
    op.drop_table("m_resoluciones")
