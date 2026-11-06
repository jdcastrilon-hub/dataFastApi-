"""m_clientes/m_proveedores: la persona debe ser de la misma empresa (FK compuesta)

m_personas es por empresa (UNIQUE (id_emp, cod_tit)), pero m_clientes y
m_proveedores solo tenian FK a id_persona: nada impedia que un cliente o proveedor
de una empresa apuntara a la persona de otra (asi quedo el proveedor generico
'INVINICIAL' de la empresa 8, que apuntaba a la persona de la empresa 1).

1. Datos: toda fila de m_clientes/m_proveedores cuya persona sea de otra empresa se
   re-apunta a una persona propia de su empresa (misma cedula; si no existe, se
   clona la persona original con el id_emp correcto).
2. UNIQUE (id_emp, id_persona) en m_personas (necesario como destino de la FK).
3. FK compuesta (id_emp, id_persona) -> m_personas (id_emp, id_persona) en
   m_clientes y m_proveedores, en reemplazo de la FK simple a id_persona.

Revision ID: b4f1c8a92e57
Revises: a7d3e5f1c209
Create Date: 2026-10-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b4f1c8a92e57'
down_revision: Union[str, Sequence[str], None] = 'a7d3e5f1c209'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# tabla -> (columna PK, nombre de la FK simple original)
TABLAS = {
    "m_clientes": ("id_cliente", "m_clientes_id_persona_fkey"),
    "m_proveedores": ("id_proveedor", "m_proveedores_id_persona_fkey"),
}

COLUMNAS_PERSONA = (
    "id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, sexo, fec_nacimiento, "
    "direccion, telefono, mail, id_ciudad, logs, fecha_mod"
)


def _reapuntar_personas_ajenas(tabla: str, pk: str) -> None:
    bind = op.get_bind()
    filas = bind.execute(sa.text(f"""
        SELECT t.{pk}, t.id_emp, p.id_persona, p.cod_tit
        FROM {tabla} t
        JOIN m_personas p ON p.id_persona = t.id_persona
        WHERE p.id_emp <> t.id_emp
    """)).fetchall()

    for id_fila, id_emp, id_persona_origen, cod_tit in filas:
        destino = bind.execute(
            sa.text("SELECT id_persona FROM m_personas WHERE id_emp = :e AND cod_tit = :c"),
            {"e": id_emp, "c": cod_tit},
        ).first()
        if destino:
            id_persona_destino = destino[0]
        else:
            id_persona_destino = bind.execute(sa.text(f"""
                INSERT INTO m_personas (id_emp, {COLUMNAS_PERSONA})
                SELECT :e, {COLUMNAS_PERSONA} FROM m_personas WHERE id_persona = :o
                RETURNING id_persona
            """), {"e": id_emp, "o": id_persona_origen}).scalar_one()
        bind.execute(
            sa.text(f"UPDATE {tabla} SET id_persona = :p WHERE {pk} = :i"),
            {"p": id_persona_destino, "i": id_fila},
        )


def upgrade() -> None:
    for tabla, (pk, _) in TABLAS.items():
        _reapuntar_personas_ajenas(tabla, pk)

    op.create_unique_constraint("m_personas_emp_persona_uniq", "m_personas", ["id_emp", "id_persona"])

    for tabla, (_, fk_simple) in TABLAS.items():
        op.drop_constraint(fk_simple, tabla, type_="foreignkey")
        op.create_foreign_key(
            f"fk_{tabla}_persona_emp", tabla, "m_personas",
            ["id_emp", "id_persona"], ["id_emp", "id_persona"],
        )


def downgrade() -> None:
    for tabla, (_, fk_simple) in TABLAS.items():
        op.drop_constraint(f"fk_{tabla}_persona_emp", tabla, type_="foreignkey")
        op.create_foreign_key(fk_simple, tabla, "m_personas", ["id_persona"], ["id_persona"])

    op.drop_constraint("m_personas_emp_persona_uniq", "m_personas", type_="unique")
