"""contabilidad 0b (paso 2): elimina los textos sueltos de cuenta

Revision ID: c4a1f6d83e27
Revises: e5b1c8d2a764

Decision del usuario (2026-11-16): los textos actuales NO se migran, se descartan y se reemplazan por
selectores de cuenta (columnas nuevas de la migracion anterior).

  m_articulos.grupo_contable, m_articulos.cta_inventario
  m_impuesto.cuenta_vta, m_impuesto.cuenta_cmp
  m_motivoajuste.cta_inventario

Antes de eliminarlas se verifico en la BD viva (pg_proc, pg_views, pg_indexes, pg_constraint,
pg_trigger) que NINGUN objeto las usa salvo sp_core_nuevaempresa, que sembraba m_motivoajuste con
cta_inventario ('1310'). Se reescribe ese procedimiento (definicion leida con pg_get_functiondef el
2026-11-16, no la de un archivo de migracion, por la deriva ya detectada en este proyecto) quitando
solo esa columna. El resto del cuerpo queda identico.

downgrade: vuelve a crear las columnas con valores por defecto neutros (los textos originales se
perdieron por decision) y restaura el procedimiento anterior.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'c4a1f6d83e27'
# Encadenada despues de e5b1c8d2a764 (Inventario fisico, que ya cuelga de b2d0c7e19a55) para mantener un solo head.
down_revision: Union[str, Sequence[str], None] = 'e5b1c8d2a764'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SP_NUEVO = r"""CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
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
        $procedure$"""

SP_VIEJO = r"""CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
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
            INSERT INTO public.m_motivoajuste (id_emp, cod_motivo, nom_motivo, signo, activo, cta_inventario, fecha_mod, logs)
            VALUES
                (p_id_emp, 'AjusteP+', 'Ajuste Positivo', 1, true, '1310', now(), v_logs),
                (p_id_emp, 'AjusteP-', 'Ajuste Negativo', -1, true, '1310', now(), v_logs);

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
        $procedure$"""


def upgrade() -> None:
    op.execute(SP_NUEVO)
    op.execute("ALTER TABLE public.m_articulos DROP COLUMN grupo_contable, DROP COLUMN cta_inventario")
    op.execute("ALTER TABLE public.m_impuesto DROP COLUMN cuenta_vta, DROP COLUMN cuenta_cmp")
    op.execute("ALTER TABLE public.m_motivoajuste DROP COLUMN cta_inventario")


def downgrade() -> None:
    op.execute("ALTER TABLE public.m_motivoajuste ADD COLUMN cta_inventario varchar(15) NOT NULL DEFAULT '0'")
    op.execute("ALTER TABLE public.m_motivoajuste ALTER COLUMN cta_inventario DROP DEFAULT")
    op.execute("ALTER TABLE public.m_impuesto ADD COLUMN cuenta_vta varchar(15) NOT NULL DEFAULT '0', "
               "ADD COLUMN cuenta_cmp varchar(15) NOT NULL DEFAULT '0'")
    op.execute("ALTER TABLE public.m_impuesto ALTER COLUMN cuenta_vta DROP DEFAULT, ALTER COLUMN cuenta_cmp DROP DEFAULT")
    op.execute("ALTER TABLE public.m_articulos ADD COLUMN grupo_contable varchar(20) NOT NULL DEFAULT 'SRV', "
               "ADD COLUMN cta_inventario varchar(15)")
    op.execute("ALTER TABLE public.m_articulos ALTER COLUMN grupo_contable DROP DEFAULT")
    op.execute(SP_VIEJO)
