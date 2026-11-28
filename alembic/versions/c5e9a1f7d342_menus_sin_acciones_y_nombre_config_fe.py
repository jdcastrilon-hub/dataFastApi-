"""core: acciones de permiso faltantes en 5 menus y nombre de la configuracion de factura electronica

Revision ID: c5e9a1f7d342
Revises: b4d8f2a6c931
Create Date: 2026-11-25 00:00:00.000000

Esos menus estaban en md_menu sin filas en md_menu_permisos: no salian en la matriz de permisos, no se
podian asignar a ningun rol y solo los veia el superadmin. Aqui solo se crean las acciones disponibles;
NO se asignan a ningun rol (deny by default: se otorgan desde Administracion > Permisos).

Ademas la hoja de Factura Electronica se llamaba "Configuracion" (igual que la carpeta de Comercial) y en
la matriz se confundia con Configuracion Comercial: pasa a "Configuracion FE".

Para menus nuevos: crearlos con POST /core/menu/agregar (o scripts/agregar_formulario_menu.py), no con un
INSERT directo en md_menu, para que no vuelva a faltar md_menu_permisos.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'c5e9a1f7d342'
down_revision = 'b4d8f2a6c931'
branch_labels = None
depends_on = None


ACCIONES_POR_MENU = {
    'VEN_CONF': ('VER', 'EDITAR'),
    'COM_CONF': ('VER', 'EDITAR'),
    'VEN_LISTA': ('VER', 'CREAR', 'EDITAR', 'BUSCAR', 'ELIMINAR'),
    'VEN_CARGA': ('VER', 'CREAR'),
    'TES_MON': ('VER', 'BUSCAR'),
}


def _lista(valores) -> str:
    return ", ".join(f"'{v}'" for v in valores)


def upgrade() -> None:
    for menu, acciones in ACCIONES_POR_MENU.items():
        op.execute(f"""
            INSERT INTO md_menu_permisos (id_menu, id_permiso)
            SELECT m.id_menu, p.id_permiso
            FROM md_menu m
            CROSS JOIN md_permisos p
            WHERE m.codigo = '{menu}' AND p.codigo IN ({_lista(acciones)})
              AND NOT EXISTS (SELECT 1 FROM md_menu_permisos x
                              WHERE x.id_menu = m.id_menu AND x.id_permiso = p.id_permiso)
            ORDER BY p.id_permiso
        """)
    op.execute("UPDATE md_menu SET nombre = 'Configuracion FE' WHERE codigo = 'VEN_FE'")


def downgrade() -> None:
    menus = _lista(ACCIONES_POR_MENU)
    filtro = f"SELECT mp.id_menu_permiso FROM md_menu_permisos mp JOIN md_menu m ON m.id_menu = mp.id_menu WHERE m.codigo IN ({menus})"
    op.execute(f"DELETE FROM md_rol_permiso WHERE id_menu_permiso IN ({filtro})")
    op.execute(f"DELETE FROM md_menu_permisos WHERE id_menu_permiso IN ({filtro})")
    op.execute("UPDATE md_menu SET nombre = 'Configuracion' WHERE codigo = 'VEN_FE'")
