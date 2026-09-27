"""prestamos_modulo_independiente

Revision ID: 32c2b1031f55
Revises: 6e4bda45d180
Create Date: 2026-09-17 21:41:44.253824

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '32c2b1031f55'
down_revision: Union[str, Sequence[str], None] = '6e4bda45d180'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Prestamos deja de colgar de TESORERIA (id_modulo=4) y pasa a ser modulo
    # independiente: catalogo + procesos/transacciones + pago + futuro monitor
    # le dan el mismo alcance que INV/COM/VEN/TES/ADM, y una empresa que no
    # presta dinero no deberia tener que apagar TODA Tesoreria para ocultarlo
    # (ni al reves). md_empresaxmodulo es un techo tipo opt-OUT (ausencia de
    # fila = habilitado, ver _ids_modulo_deshabilitados) - no se siembra nada
    # aqui a proposito, PRE nace habilitado para todas las empresas igual que
    # el resto de modulos ya existentes; quien no lo quiera lo apaga desde
    # Administracion > Modulos, mismo flujo que cualquier otro.
    op.execute("""
        INSERT INTO public.md_modulo (codigo, nombre, orden, activo)
        VALUES ('PRE', 'PRESTAMOS', 6, true)
    """)

    # Mismo patron de contenedores que ya usan INV/COM/VEN/TES: raiz + Catalogos + Procesos.
    op.execute("""
        INSERT INTO public.md_menu (id_modulo, codigo, nombre, ruta, icono, id_padre, orden, visible, activo, es_contenedor)
        VALUES (
            (SELECT id_modulo FROM public.md_modulo WHERE codigo = 'PRE'),
            'PRE', 'PRESTAMOS', '', 'payments', NULL, 6, true, true, false
        )
    """)
    op.execute("""
        INSERT INTO public.md_menu (id_modulo, codigo, nombre, id_padre, orden, visible, activo, es_contenedor)
        VALUES (
            (SELECT id_modulo FROM public.md_modulo WHERE codigo = 'PRE'),
            'PRE_MAE', 'Catalogos',
            (SELECT id_menu FROM public.md_menu WHERE codigo = 'PRE'),
            1, true, true, false
        )
    """)
    op.execute("""
        INSERT INTO public.md_menu (id_modulo, codigo, nombre, id_padre, orden, visible, activo, es_contenedor)
        VALUES (
            (SELECT id_modulo FROM public.md_modulo WHERE codigo = 'PRE'),
            'PRE_TRA', 'Procesos',
            (SELECT id_menu FROM public.md_menu WHERE codigo = 'PRE'),
            2, true, true, false
        )
    """)

    # Reubicar (UPDATE en el mismo id_menu, no borrar/recrear) los 2 formularios
    # que ya existian bajo Tesoreria - conserva cualquier permiso ya otorgado
    # en md_menu_permisos, que referencia por id_menu.
    op.execute("""
        UPDATE public.md_menu
        SET codigo = 'PRE_CONFPREST',
            id_modulo = (SELECT id_modulo FROM public.md_modulo WHERE codigo = 'PRE'),
            id_padre = (SELECT id_menu FROM public.md_menu WHERE codigo = 'PRE_MAE'),
            orden = 1
        WHERE codigo = 'TES_CONFPREST'
    """)
    op.execute("""
        UPDATE public.md_menu
        SET codigo = 'PRE_CONTRATOS',
            id_modulo = (SELECT id_modulo FROM public.md_modulo WHERE codigo = 'PRE'),
            id_padre = (SELECT id_menu FROM public.md_menu WHERE codigo = 'PRE_TRA'),
            orden = 1
        WHERE codigo = 'TES_PRESTAMO'
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("""
        UPDATE public.md_menu
        SET codigo = 'TES_PRESTAMO', id_modulo = 4, id_padre = 43, orden = 1
        WHERE codigo = 'PRE_CONTRATOS'
    """)
    op.execute("""
        UPDATE public.md_menu
        SET codigo = 'TES_CONFPREST', id_modulo = 4, id_padre = 42, orden = 4
        WHERE codigo = 'PRE_CONFPREST'
    """)
    op.execute("DELETE FROM public.md_menu WHERE codigo IN ('PRE_TRA', 'PRE_MAE', 'PRE')")
    op.execute("DELETE FROM public.md_modulo WHERE codigo = 'PRE'")
