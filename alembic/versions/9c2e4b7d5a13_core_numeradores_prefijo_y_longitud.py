"""core: md_numeradores.prefijo y longitud - codigo con prefijo configurable (SRV-0001)

Revision ID: 9c2e4b7d5a13
Revises: 7f1d3b5a92c4
Create Date: 2026-11-19 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md (seccion "Numerador del codigo de servicio")

Los numeradores por empresa (md_numeradores) solo guardaban el ultimo consecutivo; el formato (ceros a la
izquierda) estaba fijo en el codigo. Se agregan dos columnas para que un numerador pueda llevar prefijo y
longitud propios y configurables por empresa:

- prefijo  varchar(10) NOT NULL DEFAULT ''  ('' = sin prefijo)
- longitud smallint    NOT NULL DEFAULT 6   (ceros a la izquierda del consecutivo)

Las filas existentes quedan con prefijo vacio y longitud 6: ningun numerador actual cambia de comportamiento.
Hoy solo las lee el numerador SERVICIO (codigo de los articulos de servicio, por defecto 'SRV-' y 4 digitos,
que se crea la primera vez que se usa o cuando la empresa guarda su configuracion comercial).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '9c2e4b7d5a13'
down_revision = '7f1d3b5a92c4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.md_numeradores ADD COLUMN prefijo varchar(10) NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE public.md_numeradores ADD COLUMN longitud smallint NOT NULL DEFAULT 6")
    op.execute("ALTER TABLE public.md_numeradores ADD CONSTRAINT md_numeradores_longitud_check CHECK (longitud BETWEEN 1 AND 15)")
    op.execute("COMMENT ON COLUMN public.md_numeradores.prefijo IS 'Texto que antecede al consecutivo en el codigo (vacio = sin prefijo). Solo lo leen los numeradores que lo adoptan (hoy SERVICIO).'")
    op.execute("COMMENT ON COLUMN public.md_numeradores.longitud IS 'Cantidad de digitos del consecutivo, con ceros a la izquierda. Solo lo leen los numeradores que lo adoptan (hoy SERVICIO).'")


def downgrade() -> None:
    op.execute("ALTER TABLE public.md_numeradores DROP CONSTRAINT md_numeradores_longitud_check")
    op.execute("ALTER TABLE public.md_numeradores DROP COLUMN longitud")
    op.execute("ALTER TABLE public.md_numeradores DROP COLUMN prefijo")
