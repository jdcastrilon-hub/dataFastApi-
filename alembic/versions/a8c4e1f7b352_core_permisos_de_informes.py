"""core: permisos de informes (monitores) por usuario, plantilla por rol e interruptor por empresa

Crea el catalogo de informes y acciones, el interruptor por empresa, la plantilla por rol y el permiso por
usuario; siembra 11 informes (35 permisos) y la opcion de menu oculta ADM_REP (Ver / Editar).

No asigna nada a ningun rol ni usuario. La validacion en los monitores se activa en una entrega posterior.
Spec: docs/tecnica/specs/core/permisos-de-informes.md

Revision ID: a8c4e1f7b352
Revises: f4b8d2a6c139
Create Date: 2026-11-29
"""
from alembic import op
from sqlalchemy import text


revision = 'a8c4e1f7b352'
down_revision = 'f4b8d2a6c139'
branch_labels = None
depends_on = None


# (monitor, codigo, nombre, [(accion, nombre, modifica)])
VER = ('VER', 'Ver', False)
EXPORTAR = ('EXPORTAR', 'Excel', False)

CATALOGO = [
    ('INV_MON', 'REP_INVENTARIO', 'Inventario', [VER, EXPORTAR, ('KARDEX', 'Kardex', False)]),
    ('INV_MON', 'REP_VALORACION', 'Valoración de inventario', [
        VER, EXPORTAR, ('KARDEX', 'Kardex', False), ('HISTORIAL_COSTO', 'Historial de costo', False),
        ('HISTORIAL_PRECIO', 'Historial de precio', False)]),
    ('INV_MON', 'REP_STOCK_MINIMO', 'Stock mínimo', [VER, EXPORTAR]),
    ('INV_MON', 'REP_VENCIMIENTOS', 'Vencimientos próximos', [VER, EXPORTAR]),
    ('COM_MON', 'REP_COMPRAS', 'Compras realizadas', [
        VER, EXPORTAR, ('DETALLE', 'Ver detalle', False), ('DEVOLUCIONES', 'Ver devoluciones', False)]),
    ('COM_MON', 'REP_COSTOS', 'Costos', [
        VER, EXPORTAR, ('HISTORIAL', 'Historial', False), ('AJUSTAR_COSTO', 'Ajustar costo', True)]),
    ('VEN_MON', 'REP_VENTAS', 'Ventas realizadas', [VER, EXPORTAR, ('VER_FACTURA', 'Ver factura', False)]),
    ('VEN_MON', 'REP_PRECIOS', 'Precios', [
        VER, EXPORTAR, ('HISTORIAL', 'Historial', False), ('AJUSTAR_PRECIO', 'Ajustar precio', True)]),
    ('VEN_MON', 'REP_TURNOS', 'Reporte de turnos', [VER, ('VER_FACTURAS', 'Ver facturas del turno', False)]),
    ('TES_MON', 'REP_MOV_TESORERIA', 'Movimientos y saldo', [VER, EXPORTAR]),
    ('PRE_MON', 'REP_CONTRATOS', 'Contratos', [
        VER, EXPORTAR, ('VER_PRESTAMO', 'Ver préstamo', False), ('VER_CUOTAS', 'Ver cuotas', False)]),
]

TABLAS = [
    """
    CREATE TABLE public.md_reporte (
        id_reporte  serial PRIMARY KEY,
        id_menu     integer NOT NULL REFERENCES public.md_menu (id_menu),
        codigo      varchar(40) NOT NULL UNIQUE,
        nombre      varchar(80) NOT NULL,
        orden       smallint NOT NULL DEFAULT 0,
        activo      boolean NOT NULL DEFAULT true
    )
    """,
    """
    CREATE TABLE public.md_reporte_accion (
        id_reporte_accion  serial PRIMARY KEY,
        id_reporte         integer NOT NULL REFERENCES public.md_reporte (id_reporte) ON DELETE CASCADE,
        codigo             varchar(30) NOT NULL,
        nombre             varchar(60) NOT NULL,
        modifica           boolean NOT NULL DEFAULT false,
        orden              smallint NOT NULL DEFAULT 0,
        CONSTRAINT uq_md_reporte_accion UNIQUE (id_reporte, codigo)
    )
    """,
    """
    CREATE TABLE public.md_empresaxreporte (
        id_emp      integer NOT NULL REFERENCES public.md_empresas (id_emp) ON DELETE CASCADE,
        id_reporte  integer NOT NULL REFERENCES public.md_reporte (id_reporte) ON DELETE CASCADE,
        activo      boolean NOT NULL,
        fecha_mod   timestamp NOT NULL DEFAULT now(),
        CONSTRAINT pk_md_empresaxreporte PRIMARY KEY (id_emp, id_reporte)
    )
    """,
    """
    CREATE TABLE public.md_rol_reporte (
        id_rol             integer NOT NULL REFERENCES public.md_rol (id_rol) ON DELETE CASCADE,
        id_reporte_accion  integer NOT NULL
                           REFERENCES public.md_reporte_accion (id_reporte_accion) ON DELETE CASCADE,
        otorgado_por       integer,
        fecha_mod          timestamp NOT NULL DEFAULT now(),
        CONSTRAINT pk_md_rol_reporte PRIMARY KEY (id_rol, id_reporte_accion)
    )
    """,
    """
    CREATE TABLE public.md_usuario_reporte (
        id_usuario         integer NOT NULL,
        id_emp             integer NOT NULL,
        id_reporte_accion  integer NOT NULL
                           REFERENCES public.md_reporte_accion (id_reporte_accion) ON DELETE CASCADE,
        otorgado_por       integer,
        fecha_mod          timestamp NOT NULL DEFAULT now(),
        CONSTRAINT pk_md_usuario_reporte PRIMARY KEY (id_usuario, id_emp, id_reporte_accion),
        CONSTRAINT fk_md_usuario_reporte_usuarioempresa FOREIGN KEY (id_usuario, id_emp)
            REFERENCES public.md_empresaxuser (id_usuario, id_emp) ON DELETE CASCADE
    )
    """,
]


def upgrade() -> None:
    for sql in TABLAS:
        op.execute(sql)

    conexion = op.get_bind()
    for orden, (monitor, codigo, nombre, acciones) in enumerate(CATALOGO, start=1):
        id_reporte = conexion.execute(text(
            "INSERT INTO public.md_reporte (id_menu, codigo, nombre, orden) "
            "SELECT id_menu, :codigo, :nombre, :orden FROM public.md_menu WHERE codigo = :monitor "
            "RETURNING id_reporte"),
            {'monitor': monitor, 'codigo': codigo, 'nombre': nombre, 'orden': orden}).scalar()
        if id_reporte is None:
            raise RuntimeError(f'No existe el menu {monitor}: no se puede registrar el informe {codigo}')
        for orden_accion, (accion, nombre_accion, modifica) in enumerate(acciones, start=1):
            conexion.execute(text(
                "INSERT INTO public.md_reporte_accion (id_reporte, codigo, nombre, modifica, orden) "
                "VALUES (:r, :c, :n, :m, :o)"),
                {'r': id_reporte, 'c': accion, 'n': nombre_accion, 'm': modifica, 'o': orden_accion})

    # Opcion oculta de Administracion para repartir informes (mismo esquema que ADM_MOD)
    id_menu = conexion.execute(text(
        "INSERT INTO public.md_menu (id_modulo, id_padre, codigo, nombre, ruta, orden, visible, activo, "
        "                            es_contenedor, permite_favorito) "
        "SELECT id_modulo, id_padre, 'ADM_REP', 'Informes', '/administracion/informes', 6, false, true, "
        "       false, false FROM public.md_menu WHERE codigo = 'ADM_MOD' "
        "RETURNING id_menu")).scalar()
    if id_menu is None:
        raise RuntimeError('No existe el menu ADM_MOD: no se puede registrar ADM_REP')
    conexion.execute(text(
        "INSERT INTO public.md_menu_permisos (id_menu, id_permiso) "
        "SELECT :m, id_permiso FROM public.md_permisos WHERE codigo IN ('VER', 'EDITAR')"), {'m': id_menu})


def downgrade() -> None:
    for tabla in ('md_usuario_reporte', 'md_rol_reporte', 'md_empresaxreporte', 'md_reporte_accion', 'md_reporte'):
        op.execute(f'DROP TABLE public.{tabla}')
    op.execute("DELETE FROM public.md_rol_permiso WHERE id_menu_permiso IN "
               "(SELECT mp.id_menu_permiso FROM public.md_menu_permisos mp "
               " JOIN public.md_menu m ON m.id_menu = mp.id_menu WHERE m.codigo = 'ADM_REP')")
    op.execute("DELETE FROM public.md_menu_permisos WHERE id_menu IN "
               "(SELECT id_menu FROM public.md_menu WHERE codigo = 'ADM_REP')")
    op.execute("DELETE FROM public.md_menu WHERE codigo = 'ADM_REP'")
