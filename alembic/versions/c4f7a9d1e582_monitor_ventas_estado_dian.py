"""monitor de ventas realizadas: filtro por estado ante la DIAN

monitoroperaciones_ventas_vista1 y monitoroperaciones_ventas_kpi ganan el parametro `param_estado_dian` (al final, con
valor por defecto: quien no lo manda recibe lo mismo de siempre). Valores: VALIDADA, PENDIENTE (pendiente o enviando),
ERROR_DATOS, RECHAZADA, SIN_FE (la venta no tiene factura electronica), POR_ATENDER (cualquier factura electronica
que todavia no esta validada); NULL o vacio = todas. Solo cambia el filtro: las columnas que devuelven son las mismas.
Se reescriben desde las definiciones vivas (las funciones se editan tambien por fuera de las sesiones).

Revision ID: c4f7a9d1e582
Revises: b8d2f4a6c013
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'c4f7a9d1e582'
down_revision: Union[str, Sequence[str], None] = 'b8d2f4a6c013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FILTRO_ESTADO = r"""
    IF param_estado_dian IS NOT NULL AND param_estado_dian <> '' THEN
        v_sql := v_sql || CASE param_estado_dian
            WHEN 'VALIDADA' THEN ' AND FE.estado = ''VALIDADA'''
            WHEN 'PENDIENTE' THEN ' AND FE.estado IN (''PENDIENTE'', ''ENVIANDO'')'
            WHEN 'ERROR_DATOS' THEN ' AND FE.estado = ''ERROR_DATOS'''
            WHEN 'RECHAZADA' THEN ' AND FE.estado = ''RECHAZADA'''
            WHEN 'SIN_FE' THEN ' AND FE.id IS NULL'
            WHEN 'POR_ATENDER' THEN ' AND FE.estado IN (''PENDIENTE'', ''ENVIANDO'', ''ERROR_DATOS'', ''RECHAZADA'')'
            ELSE ''
        END;
    END IF;
"""

VISTA1_NUEVA = r"""CREATE OR REPLACE FUNCTION public.monitoroperaciones_ventas_vista1(param_id_emp integer, param_fecha_inicial date, param_fecha_final date, param_sucursal_id integer, param_caja_id integer, param_limit integer, param_pagina integer, param_tipos_documento text[] DEFAULT NULL::text[], param_solo_con_descuento boolean DEFAULT false, param_clientes integer[] DEFAULT NULL::integer[], param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true, param_estado_dian text DEFAULT NULL::text)
 RETURNS TABLE(id_trans integer, nombre_sucursal character varying, tipo_documento character varying, factura text, fecha date, nombre_cliente character varying, nombre_caja character varying, importe numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'SELECT A.id_trans, S.nom_sucursal, COALESCE(MD.clase_docum, ''Sin Clasificar''), COALESCE(A.serie_docum || A.nro_docum::text, ''Pendiente''), A.fec_doc, C.nom_cliente,
                CJ.nom_caja, A.imp_total
              FROM t_facturas A
              INNER JOIN m_sucursales S ON S.id = A.id_sucursal_emp
              INNER JOIN m_clientes C ON C.id_cliente = A.id_cliente
              LEFT JOIN m_documventas MD ON MD.id_emp = A.id_emp AND MD.id_sucursal_emp = A.id_sucursal_emp AND MD.documento = A.documento
              LEFT JOIN t_facturaelectronica FE ON FE.id_emp = A.id_emp AND FE.id_trans = A.id_trans
              LEFT JOIN m_cajas CJ ON CJ.id = COALESCE((SELECT T.id_caja FROM t_abrirturno T WHERE T.id = A.id_turno), A.id_caja)
              WHERE A.id_emp = $1 AND A.fec_doc BETWEEN $2 AND $3';

    IF param_sucursal_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_sucursal_emp = ' || param_sucursal_id;
    END IF;

    IF param_caja_id <> 0 THEN
        v_sql := v_sql || ' AND (A.id_caja = ' || param_caja_id || ' OR EXISTS (SELECT 1 FROM t_abrirturno T WHERE T.id = A.id_turno AND T.id_caja = ' || param_caja_id || '))';
    END IF;

    IF param_solo_con_descuento THEN
        v_sql := v_sql || ' AND A.imp_descuento > 0';
    END IF;

    v_sql := v_sql || ' AND ($4 IS NULL OR array_length($4,1) IS NULL OR COALESCE(MD.clase_docum, ''Sin Clasificar'') = ANY($4))';
    v_sql := v_sql || ' AND ($5 IS NULL OR array_length($5,1) IS NULL OR A.id_cliente = ANY($5))';
    v_sql := v_sql || ' AND EXISTS (SELECT 1 FROM td_facturas D WHERE D.id_emp = A.id_emp AND D.id_trans = A.id_trans AND ($6 IS NULL OR array_length($6,1) IS NULL OR D.id_articulo = ANY($6)))';
""" + FILTRO_ESTADO + r"""
    IF param_incluir_limite THEN
        v_sql := v_sql || ' ORDER BY A.id_trans DESC LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
    ELSE
        v_sql := v_sql || ' ORDER BY A.id_trans DESC';
    END IF;

    RETURN QUERY EXECUTE v_sql USING param_id_emp, param_fecha_inicial, param_fecha_final, param_tipos_documento, param_clientes, param_articulos;
END;
$function$
"""

KPI_NUEVA = r"""CREATE OR REPLACE FUNCTION public.monitoroperaciones_ventas_kpi(param_id_emp integer, param_fecha_inicial date, param_fecha_final date, param_sucursal_id integer, param_caja_id integer, param_tipos_documento text[] DEFAULT NULL::text[], param_solo_con_descuento boolean DEFAULT false, param_clientes integer[] DEFAULT NULL::integer[], param_articulos integer[] DEFAULT NULL::integer[], param_estado_dian text DEFAULT NULL::text)
 RETURNS TABLE(totalventas integer, valorvendido numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'SELECT cast(count(*) as integer), COALESCE(sum(A.imp_total), 0)
              FROM t_facturas A
              LEFT JOIN m_documventas MD ON MD.id_emp = A.id_emp AND MD.id_sucursal_emp = A.id_sucursal_emp AND MD.documento = A.documento
              LEFT JOIN t_facturaelectronica FE ON FE.id_emp = A.id_emp AND FE.id_trans = A.id_trans
              WHERE A.id_emp = $1 AND A.fec_doc BETWEEN $2 AND $3';

    IF param_sucursal_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_sucursal_emp = ' || param_sucursal_id;
    END IF;

    IF param_caja_id <> 0 THEN
        v_sql := v_sql || ' AND (A.id_caja = ' || param_caja_id || ' OR EXISTS (SELECT 1 FROM t_abrirturno T WHERE T.id = A.id_turno AND T.id_caja = ' || param_caja_id || '))';
    END IF;

    IF param_solo_con_descuento THEN
        v_sql := v_sql || ' AND A.imp_descuento > 0';
    END IF;

    v_sql := v_sql || ' AND ($4 IS NULL OR array_length($4,1) IS NULL OR COALESCE(MD.clase_docum, ''Sin Clasificar'') = ANY($4))';
    v_sql := v_sql || ' AND ($5 IS NULL OR array_length($5,1) IS NULL OR A.id_cliente = ANY($5))';
    v_sql := v_sql || ' AND EXISTS (SELECT 1 FROM td_facturas D WHERE D.id_emp = A.id_emp AND D.id_trans = A.id_trans AND ($6 IS NULL OR array_length($6,1) IS NULL OR D.id_articulo = ANY($6)))';
""" + FILTRO_ESTADO + r"""
    RETURN QUERY EXECUTE v_sql USING param_id_emp, param_fecha_inicial, param_fecha_final, param_tipos_documento, param_clientes, param_articulos;
END;
$function$
"""

# Definiciones anteriores (sin el filtro), para el downgrade
VISTA1_ANTERIOR = VISTA1_NUEVA.replace(", param_estado_dian text DEFAULT NULL::text)", ")") \
    .replace("              LEFT JOIN t_facturaelectronica FE ON FE.id_emp = A.id_emp AND FE.id_trans = A.id_trans\n", "") \
    .replace(FILTRO_ESTADO, "")
KPI_ANTERIOR = KPI_NUEVA.replace(", param_estado_dian text DEFAULT NULL::text)", ")") \
    .replace("              LEFT JOIN t_facturaelectronica FE ON FE.id_emp = A.id_emp AND FE.id_trans = A.id_trans\n", "") \
    .replace(FILTRO_ESTADO, "")

FIRMA_VISTA1_ANTERIOR = "monitoroperaciones_ventas_vista1(integer,date,date,integer,integer,integer,integer,text[],boolean,integer[],integer[],boolean)"
FIRMA_KPI_ANTERIOR = "monitoroperaciones_ventas_kpi(integer,date,date,integer,integer,text[],boolean,integer[],integer[])"
FIRMA_VISTA1_NUEVA = FIRMA_VISTA1_ANTERIOR[:-1] + ",text)"
FIRMA_KPI_NUEVA = FIRMA_KPI_ANTERIOR[:-1] + ",text)"


def upgrade() -> None:
    # Cambia la lista de parametros: no se puede CREATE OR REPLACE sobre la firma anterior
    op.execute(f"DROP FUNCTION public.{FIRMA_VISTA1_ANTERIOR}")
    op.execute(f"DROP FUNCTION public.{FIRMA_KPI_ANTERIOR}")
    op.execute(VISTA1_NUEVA)
    op.execute(KPI_NUEVA)


def downgrade() -> None:
    op.execute(f"DROP FUNCTION public.{FIRMA_VISTA1_NUEVA}")
    op.execute(f"DROP FUNCTION public.{FIRMA_KPI_NUEVA}")
    op.execute(VISTA1_ANTERIOR)
    op.execute(KPI_ANTERIOR)
