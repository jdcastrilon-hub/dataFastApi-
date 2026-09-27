"""moneda_por_empresa_y_fk_prestamos

Revision ID: 6e4bda45d180
Revises: ada8fca84ac0
Create Date: 2026-09-17 20:26:34.351874

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6e4bda45d180'
down_revision: Union[str, Sequence[str], None] = 'ada8fca84ac0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # m_moneda: a diferencia de m_periodicidad/m_formulaprestamo (catalogos
    # GLOBALES con opt-in por empresa vía tabla puente), moneda se decidio
    # (2026-09-17) que fuera un catalogo per-empresa directo, mismo shape que
    # m_banco/m_cajas/m_mediopagos - cada empresa maneja sus propias filas,
    # sin capa de opt-in intermedia. Reemplaza el placeholder "id_moneda
    # nullable sin FK" que traia t_prestamos desde su migracion original.
    op.execute("""
        CREATE TABLE public.m_moneda (
            id          SERIAL PRIMARY KEY,
            id_emp      integer NOT NULL REFERENCES public.md_empresas(id_emp),
            codigo      varchar(10) NOT NULL,
            nombre      varchar(50) NOT NULL,
            activo      boolean NOT NULL DEFAULT true,
            fecha_mod   timestamp DEFAULT now(),
            CONSTRAINT m_moneda_unique UNIQUE (id_emp, codigo)
        )
    """)

    # Semilla: COP para cada empresa ya existente, asi el combo de Prestamos
    # nunca sale vacio (a diferencia del opt-in de periodicidad/formula, que
    # se dejo vacio a proposito - moneda no tiene el mismo caso de "negocio
    # que no la necesita", toda empresa opera en al menos una moneda).
    op.execute("""
        INSERT INTO public.m_moneda (id_emp, codigo, nombre)
        SELECT id_emp, 'COP', 'Peso Colombiano' FROM public.md_empresas
    """)

    # t_prestamos.id_moneda nacio sin FK (no existia m_moneda todavia). Tabla
    # vacia hoy (modulo Prestamos aun no tiene flujo de guardado), asi que la
    # FK se agrega directo sin backfill.
    op.execute("""
        ALTER TABLE public.t_prestamos
        ADD CONSTRAINT t_prestamos_id_moneda_fkey FOREIGN KEY (id_moneda)
        REFERENCES public.m_moneda(id)
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE public.t_prestamos DROP CONSTRAINT t_prestamos_id_moneda_fkey")
    op.execute("DROP TABLE IF EXISTS public.m_moneda")
