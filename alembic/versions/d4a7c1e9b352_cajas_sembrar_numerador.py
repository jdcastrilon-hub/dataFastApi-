"""cajas: sembrar el numerador CAJA con el mayor codigo numerico de cada empresa

Revision ID: d4a7c1e9b352
Revises: c1d6f4a8e925
Create Date: 2026-12-10 00:00:00.000000

Spec: docs/tecnica/specs/core/autonumeracion-catalogos.md

El codigo de caja pasa a generarlo el sistema (01, 02, 03...). Las cajas existentes conservan su codigo, y
m_cajas es unica por (id_emp, id_sucursal_emp, cod_caja): sin sembrar, una empresa que ya tenga "01" escrito a
mano recibiria otra vez "01". Solo se miran los codigos que son numeros; los de texto ("Caj001", "General")
no chocan con la serie.

Downgrade: no hace nada, el valor anterior del contador no se puede reconstruir y dejarlo alto es inofensivo.
"""
from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision = 'd4a7c1e9b352'
down_revision = 'c1d6f4a8e925'
branch_labels = None
depends_on = None


def aplicar(conn) -> None:
    """Cuerpo de la migracion sobre una conexion (separado para poder probarlo dentro de una transaccion que se descarta)."""
    # Hasta 9 digitos: lo que cabe en ultimo_valor (integer)
    conn.execute(text("""
        INSERT INTO public.md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo, prefijo, longitud)
        SELECT id_emp, 'CAJA', MAX(btrim(cod_caja)::integer), true, '', 6
        FROM public.m_cajas
        WHERE btrim(cod_caja) ~ '^[0-9]{1,9}$'
        GROUP BY id_emp
        ON CONFLICT (id_emp, codigo)
        DO UPDATE SET ultimo_valor = GREATEST(md_numeradores.ultimo_valor, EXCLUDED.ultimo_valor)
    """))


def upgrade() -> None:
    aplicar(op.get_bind())


def downgrade() -> None:
    pass
