"""cliente consumidor final (222222222222) por defecto en cada empresa

- sp_core_nuevaempresa: ademas de lo que ya siembra, crea la persona y el cliente "CONSUMIDOR FINAL"
  (CC 222222222222, persona natural, ciudad de la empresa, sin direccion ni correo). Se crea siempre,
  este o no activa la facturacion electronica: es el cliente por defecto del POS / venta directa.
- Se crea tambien para la empresa 1 (ya existente). Es idempotente (no duplica si ya existe).
- downgrade: restaura el SP anterior; NO borra el cliente (puede tener ventas).

Revision ID: f8c1d3a5b719
Revises: e5b7d9f1a328
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'f8c1d3a5b719'
down_revision: Union[str, Sequence[str], None] = 'e5b7d9f1a328'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Se inserta con {emp} = "p_id_emp" dentro del SP, o con el id literal para empresas ya existentes.
BLOQUE_CONSUMIDOR_FINAL = """
            -- Cliente por defecto "Consumidor final" (DIAN: CC 222222222222). Se crea siempre,
            -- aunque la facturacion electronica no este activa. Idempotente.
            INSERT INTO public.m_personas (id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, direccion, telefono, mail,
                                           id_ciudad, id_emp, tipo_persona, logs, fecha_mod)
            SELECT (SELECT id FROM public.m_tipodocumentos WHERE cod_tipodoc = 'CC'),
                   '222222222222', 'CONSUMIDOR', 'FINAL', 'CONSUMIDOR FINAL', '', '', '',
                   e.cod_ciudad, e.id_emp, 'N', e.logs, now()
            FROM public.md_empresas e
            WHERE e.id_emp = {emp}
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            INSERT INTO public.m_clientes (id_emp, id_persona, cod_tit, nom_cliente, activo, observacion, logs, fecha_mod)
            SELECT p.id_emp, p.id_persona, p.cod_tit, p.nombre_completo, true, 'Cliente por defecto (consumidor final)', p.logs, now()
            FROM public.m_personas p
            WHERE p.id_emp = {emp} AND p.cod_tit = '222222222222'
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;
"""

MARCADOR = "            -- Tipos de disponibilidad por defecto (VENTAS, MOVIMIENTOS, REPOSICION):"

SP_ANTES = r"""CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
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

            -- Tipos de disponibilidad por defecto (VENTAS, MOVIMIENTOS, REPOSICION):
            -- debe ir DESPUES de crear el estado 'Disponible' (es el que suma).
            CALL public.sp_stock_sembrar_disponibilidad(p_id_emp);
        END;
        $procedure$
"""

assert MARCADOR in SP_ANTES
SP_DESPUES = SP_ANTES.replace(MARCADOR, BLOQUE_CONSUMIDOR_FINAL.format(emp="p_id_emp") + "\n" + MARCADOR)


def upgrade() -> None:
    op.execute(SP_DESPUES)
    # Empresa 1 (ya existente)
    op.execute("DO $do$ BEGIN " + BLOQUE_CONSUMIDOR_FINAL.format(emp="1") + " END $do$;")


def downgrade() -> None:
    op.execute(SP_ANTES)
