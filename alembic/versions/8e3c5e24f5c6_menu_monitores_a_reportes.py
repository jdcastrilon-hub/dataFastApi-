"""menu_monitores_a_reportes

Revision ID: 8e3c5e24f5c6
Revises: 4b7e1c9a2f38
Create Date: 2026-10-05 19:07:58.609825

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8e3c5e24f5c6'
down_revision: Union[str, Sequence[str], None] = '4b7e1c9a2f38'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Validando con usuarios, "Monitor" confundia (suena a pantalla/monitoreo
    # en vivo, no a algo que se consulta). Solo cambia el texto visible del
    # menu: se mantienen codigos (INV_MON, COM_MON...), rutas (/monitorstock...)
    # y modulos, porque permisos, enlaces y codigo dependen de ellos. Adentro
    # de cada pantalla el encabezado dice "Informe de ..." y el selector
    # "Tipo de Informe". Se busca por codigo (unico), no por id_menu, que
    # puede variar entre ambientes. De paso se unifican tildes y el nombre de
    # Ventas (menu decia "Monitor Ventas", la pantalla "Monitor de Operaciones").
    op.execute("""
        UPDATE public.md_menu AS m SET nombre = v.nombre
        FROM (VALUES
            ('INV_MON', 'Reportes de Stock'),
            ('COM_MON', 'Reportes de Compras'),
            ('VEN_MON', 'Reportes de Ventas'),
            ('TES_MON', 'Reportes de Tesorería'),
            ('PRE_MON', 'Reportes de Préstamos')
        ) AS v(codigo, nombre)
        WHERE m.codigo = v.codigo
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("""
        UPDATE public.md_menu AS m SET nombre = v.nombre
        FROM (VALUES
            ('INV_MON', 'Monitor de Stock'),
            ('COM_MON', 'Monitor Compras'),
            ('VEN_MON', 'Monitor Ventas'),
            ('TES_MON', 'Monitor Tesoreria'),
            ('PRE_MON', 'Monitor Prestamos')
        ) AS v(codigo, nombre)
        WHERE m.codigo = v.codigo
    """)
