"""Menu: icono propio para cada pantalla

Solo datos: llena md_menu.icono (nombres de Material Icons) en las pantallas y subgrupos que no tenian.
Se ven en la vista de modulo y en los accesos rapidos. El menu lateral sigue pintando iconos solo en los
modulos y en sus accesos directos (reportes), por regla del frontend (menutree).

No pisa un icono ya asignado. Spec: docs/tecnica/specs/core/inicio-y-favoritos.md

Revision ID: b3d8f1a6c924
Revises: a7c2e9f4b318
Create Date: 2026-11-28
"""
from alembic import op
from sqlalchemy import text


revision = 'b3d8f1a6c924'
down_revision = 'a7c2e9f4b318'
branch_labels = None
depends_on = None


ICONOS = {
    # Inventario
    'INV_CONF': 'tune', 'INV_BOD': 'warehouse', 'INV_ART': 'widgets', 'INV_CAT': 'category',
    'INV_UNI': 'straighten', 'INV_MOT': 'rule', 'INV_EST': 'flag', 'INV_AJU': 'exposure',
    'INV_TRAS': 'swap_horiz', 'INV_CARGA': 'upload_file', 'INV_TOMA': 'fact_check',
    'INV_TOMA_FIS': 'checklist', 'INV_TOMA_RES': 'assignment_turned_in',
    # Compras
    'COM_CONF': 'settings_suggest', 'COM_PRO': 'local_shipping', 'COM_MOV': 'rule_folder',
    'COM_UTILCAT': 'percent', 'COM_IMPUESTO': 'calculate', 'COM_COMPRA': 'add_shopping_cart',
    'COM_DEVOL': 'assignment_return',
    # Comercial
    'VEN_DOC': 'description', 'VEN_CONF': 'display_settings', 'VEN_CLI': 'groups',
    'VEN_MED': 'credit_card', 'VEN_MOTIVO': 'live_help', 'VEN_SERV': 'handyman',
    'VEN_SUBPOS': 'storefront', 'VEN_TURNO': 'lock_open', 'VEN_POS': 'receipt', 'VEN_CIERRE': 'lock',
    'VEN_MOV': 'currency_exchange', 'VEN_SUBLPRE': 'request_quote', 'VEN_LISTA': 'sell',
    'VEN_CARGA': 'price_change', 'VEN_DIRECT': 'receipt_long', 'VEN_NOTACR': 'undo',
    'VEN_FE': 'settings_ethernet', 'VEN_RESOL': 'verified', 'VEN_FEMON': 'cloud_done',
    # Tesoreria
    'TES_CAJA': 'account_balance_wallet', 'TES_CONCEPTO': 'label', 'TES_BANCO': 'assured_workload',
    # Prestamos
    'PRE_CONFPREST': 'build_circle', 'PRE_CONTRATOS': 'handshake',
    # Contabilidad
    'CON_CONF': 'settings', 'CON_CTA': 'account_tree', 'CON_AUX': 'contacts', 'CON_RUB': 'folder_special',
    'CON_CC': 'hub', 'CON_TCOMP': 'topic', 'CON_GRUPO': 'workspaces', 'CON_COMP': 'menu_book',
}


def upgrade() -> None:
    conexion = op.get_bind()
    sentencia = text("UPDATE public.md_menu SET icono = :icono "
                     "WHERE codigo = :codigo AND coalesce(icono, '') = ''")
    for codigo, icono in ICONOS.items():
        conexion.execute(sentencia, {'codigo': codigo, 'icono': icono})


def downgrade() -> None:
    conexion = op.get_bind()
    sentencia = text("UPDATE public.md_menu SET icono = NULL WHERE codigo = :codigo AND icono = :icono")
    for codigo, icono in ICONOS.items():
        conexion.execute(sentencia, {'codigo': codigo, 'icono': icono})
