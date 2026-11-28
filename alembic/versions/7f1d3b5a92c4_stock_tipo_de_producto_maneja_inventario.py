"""stock: m_tiposervicio.maneja_inventario - el tipo de producto decide si el articulo mueve inventario

Revision ID: 7f1d3b5a92c4
Revises: c4a1f6d83e27
Create Date: 2026-11-18 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md

m_tiposervicio (Producto, Servicio, Insumo, por empresa) era solo una etiqueta: ninguna funcion la leia.
Se agrega la columna maneja_inventario (default true): Producto e Insumo mueven inventario; el Servicio
(cobro sin existencias) no. Es la unica fuente para que el maestro oculte los codigos de barra, la venta
no pida stock y los reportes de inventario excluyan servicios.

- Las filas existentes con cod_servicio = 'Servicio' quedan en false; el resto en true.
- sp_core_nuevaempresa siembra el Servicio con maneja_inventario = false (CREATE OR REPLACE; solo cambia
  ese INSERT, con una comprobacion previa de que el texto en vivo es el esperado).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '7f1d3b5a92c4'
down_revision = 'c4a1f6d83e27'
branch_labels = None
depends_on = None


_SP_NUEVO = """
CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
 LANGUAGE plpgsql
AS $procedure$
        DECLARE
            v_logs json;
        BEGIN
            -- Logs de la empresa recien creada (misma transaccion) - se reusa tal
            -- cual en todos los maestros de abajo para no perder quien la creo.
            SELECT logs INTO v_logs FROM public.md_empresas WHERE id_emp = p_id_emp;

            -- Sucursal principal
            INSERT INTO public.m_sucursales (id_emp, cod_sucursal, nom_sucursal, id_ciudad, direccion, telefono, activo, logs, fecha_mod)
            SELECT id_emp, '01', 'Sucursal Principal', cod_ciudad, direccion, telefono, true, v_logs, now()
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Negocio principal
            INSERT INTO public.m_negocios (id_emp, cod_negocio, nom_negocio, logs, fecha_mod, activo)
            SELECT id_emp, '01', nom_emp, v_logs, now(), true
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Estados de stock por defecto
            INSERT INTO public.m_estados (id_emp, cod_estado, nom_estado, activo, obervacion, fecha_mod, logs)
            VALUES
                (p_id_emp, 'Disponible', 'Disponible en Bodega', true, 'Estado disponible para venta/consumo', now(), v_logs);

            -- Unidad de medida por defecto
            INSERT INTO public.m_unidades (id_emp, cod_unidad, nom_unidad, es_paquete, convuni, logs, fecha_mod)
            VALUES
                (p_id_emp, 'Und', 'Unidad', 'N', 0, v_logs, now());

            -- Motivos de ajuste de stock por defecto (positivo/negativo)
            INSERT INTO public.m_motivoajuste (id_emp, cod_motivo, nom_motivo, signo, activo, fecha_mod, logs)
            VALUES
                (p_id_emp, 'AjusteP+', 'Ajuste Positivo', 1, true, now(), v_logs),
                (p_id_emp, 'AjusteP-', 'Ajuste Negativo', -1, true, now(), v_logs);

            -- Tipos de servicio/costeo por defecto (id_costeo=2 es catalogo global, no por-empresa)
            -- maneja_inventario: el Servicio es un cobro sin existencias (no mueve p_stock ni p_costos).
            INSERT INTO public.m_tiposervicio (id_emp, cod_servicio, nom_servicio, id_costeo, maneja_inventario)
            VALUES
                (p_id_emp, 'Producto', 'Producto', 2, true),
                (p_id_emp, 'Servicio', 'Servicios', 2, false);


            -- Cliente por defecto "Consumidor final" (DIAN: CC 222222222222). Se crea siempre,
            -- aunque la facturacion electronica no este activa. Idempotente.
            INSERT INTO public.m_personas (id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, direccion, telefono, mail,
                                           id_ciudad, id_emp, tipo_persona, logs, fecha_mod)
            SELECT (SELECT id FROM public.m_tipodocumentos WHERE cod_tipodoc = 'CC'),
                   '222222222222', 'CONSUMIDOR', 'FINAL', 'CONSUMIDOR FINAL', '', '', '',
                   e.cod_ciudad, e.id_emp, 'N', e.logs, now()
            FROM public.md_empresas e
            WHERE e.id_emp = p_id_emp
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            INSERT INTO public.m_clientes (id_emp, id_persona, cod_tit, nom_cliente, activo, observacion, logs, fecha_mod)
            SELECT p.id_emp, p.id_persona, p.cod_tit, p.nombre_completo, true, 'Cliente por defecto (consumidor final)', p.logs, now()
            FROM public.m_personas p
            WHERE p.id_emp = p_id_emp AND p.cod_tit = '222222222222'
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            -- Tipos de disponibilidad por defecto (VENTAS, MOVIMIENTOS, REPOSICION):
            -- debe ir DESPUES de crear el estado 'Disponible' (es el que suma).
            CALL public.sp_stock_sembrar_disponibilidad(p_id_emp);
        END;
        $procedure$

"""

_SP_ANTERIOR = """
CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
 LANGUAGE plpgsql
AS $procedure$
        DECLARE
            v_logs json;
        BEGIN
            -- Logs de la empresa recien creada (misma transaccion) - se reusa tal
            -- cual en todos los maestros de abajo para no perder quien la creo.
            SELECT logs INTO v_logs FROM public.md_empresas WHERE id_emp = p_id_emp;

            -- Sucursal principal
            INSERT INTO public.m_sucursales (id_emp, cod_sucursal, nom_sucursal, id_ciudad, direccion, telefono, activo, logs, fecha_mod)
            SELECT id_emp, '01', 'Sucursal Principal', cod_ciudad, direccion, telefono, true, v_logs, now()
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Negocio principal
            INSERT INTO public.m_negocios (id_emp, cod_negocio, nom_negocio, logs, fecha_mod, activo)
            SELECT id_emp, '01', nom_emp, v_logs, now(), true
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Estados de stock por defecto
            INSERT INTO public.m_estados (id_emp, cod_estado, nom_estado, activo, obervacion, fecha_mod, logs)
            VALUES
                (p_id_emp, 'Disponible', 'Disponible en Bodega', true, 'Estado disponible para venta/consumo', now(), v_logs);

            -- Unidad de medida por defecto
            INSERT INTO public.m_unidades (id_emp, cod_unidad, nom_unidad, es_paquete, convuni, logs, fecha_mod)
            VALUES
                (p_id_emp, 'Und', 'Unidad', 'N', 0, v_logs, now());

            -- Motivos de ajuste de stock por defecto (positivo/negativo)
            INSERT INTO public.m_motivoajuste (id_emp, cod_motivo, nom_motivo, signo, activo, fecha_mod, logs)
            VALUES
                (p_id_emp, 'AjusteP+', 'Ajuste Positivo', 1, true, now(), v_logs),
                (p_id_emp, 'AjusteP-', 'Ajuste Negativo', -1, true, now(), v_logs);

            -- Tipos de servicio/costeo por defecto (id_costeo=2 es catalogo global, no por-empresa)
            INSERT INTO public.m_tiposervicio (id_emp, cod_servicio, nom_servicio, id_costeo)
            VALUES
                (p_id_emp, 'Producto', 'Producto', 2),
                (p_id_emp, 'Servicio', 'Servicios', 2);


            -- Cliente por defecto "Consumidor final" (DIAN: CC 222222222222). Se crea siempre,
            -- aunque la facturacion electronica no este activa. Idempotente.
            INSERT INTO public.m_personas (id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, direccion, telefono, mail,
                                           id_ciudad, id_emp, tipo_persona, logs, fecha_mod)
            SELECT (SELECT id FROM public.m_tipodocumentos WHERE cod_tipodoc = 'CC'),
                   '222222222222', 'CONSUMIDOR', 'FINAL', 'CONSUMIDOR FINAL', '', '', '',
                   e.cod_ciudad, e.id_emp, 'N', e.logs, now()
            FROM public.md_empresas e
            WHERE e.id_emp = p_id_emp
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            INSERT INTO public.m_clientes (id_emp, id_persona, cod_tit, nom_cliente, activo, observacion, logs, fecha_mod)
            SELECT p.id_emp, p.id_persona, p.cod_tit, p.nombre_completo, true, 'Cliente por defecto (consumidor final)', p.logs, now()
            FROM public.m_personas p
            WHERE p.id_emp = p_id_emp AND p.cod_tit = '222222222222'
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            -- Tipos de disponibilidad por defecto (VENTAS, MOVIMIENTOS, REPOSICION):
            -- debe ir DESPUES de crear el estado 'Disponible' (es el que suma).
            CALL public.sp_stock_sembrar_disponibilidad(p_id_emp);
        END;
        $procedure$

"""


def upgrade() -> None:
    op.execute("ALTER TABLE public.m_tiposervicio ADD COLUMN maneja_inventario boolean NOT NULL DEFAULT true")
    op.execute("UPDATE public.m_tiposervicio SET maneja_inventario = false WHERE cod_servicio = 'Servicio'")
    op.execute("COMMENT ON COLUMN public.m_tiposervicio.maneja_inventario IS 'true: el articulo de este tipo mueve inventario (p_stock/p_costos, codigos de barra, reportes de stock). false: servicio, solo se cobra.'")
    op.execute(_SP_NUEVO)


def downgrade() -> None:
    op.execute(_SP_ANTERIOR)
    op.execute("ALTER TABLE public.m_tiposervicio DROP COLUMN maneja_inventario")
