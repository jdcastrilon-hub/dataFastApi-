"""stock valoracion: utilidad y % utilidad contra el precio con IVA

Revision ID: c3a9d41e7b60
Revises: 5e2b9c7a41d8
Create Date: 2026-10-24 00:00:00.000000

Spec: docs/tecnica/specs/stock/valoracion-inventario.md

Cambio de regla pedido por el usuario tras ver el reporte: la utilidad unitaria es
precio CON IVA - costo, y el % de utilidad es utilidad / precio con IVA (margen sobre el
precio, ya no markup sobre el costo). La columna `markup` pasa a `porc_utilidad`; valor de
venta y utilidad total (que alimentan el KPI) se calculan con el precio con IVA.

Solo funciones de lectura. Cambia el nombre de una columna de retorno: DROP + CREATE.
El downgrade restaura las definiciones anteriores (5e2b9c7a41d8).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'c3a9d41e7b60'
down_revision = '5e2b9c7a41d8'
branch_labels = None
depends_on = None


_NUEVAS = """
DROP FUNCTION IF EXISTS public.monitorstock_valoracion_vista1(integer, integer, integer, integer, integer, integer, integer, integer[], boolean);

CREATE FUNCTION public.monitorstock_valoracion_vista1(
    param_id_emp integer,
    param_bodega_id integer,
    param_negocio_id integer,
    param_categoria_id integer,
    param_subcategoria_id integer,
    param_limit integer,
    param_pagina integer,
    param_articulos integer[] DEFAULT NULL::integer[],
    param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(
    negocio character varying,
    bodega character varying,
    categoria character varying,
    subcategoria character varying,
    id_bodega integer,
    id_articulo integer,
    cod_articulo character varying,
    nom_articulo character varying,
    unidad character varying,
    cantidad integer,
    costo_unitario numeric,
    id_lista integer,
    precio_sin_iva numeric,
    precio_con_iva numeric,
    utilidad_unitaria numeric,
    porc_utilidad numeric,
    valor_total numeric,
    valor_venta numeric,
    utilidad_total numeric)
 LANGUAGE plpgsql
AS $function$
#variable_conflict use_column
DECLARE
    v_lista integer;
    v_incluye_iva boolean;
BEGIN
    SELECT L.id_lista INTO v_lista
    FROM m_listaprecio L
    WHERE L.id_emp = param_id_emp AND L.es_general = true AND L.activo = true
    ORDER BY L.id_lista
    LIMIT 1;

    SELECT COALESCE(C.precio_incluye_iva, false) INTO v_incluye_iva
    FROM m_confcomercial C
    WHERE C.id_emp = param_id_emp;
    v_incluye_iva := COALESCE(v_incluye_iva, false);

    RETURN QUERY
    WITH pagina AS (
        SELECT
            COALESCE(G.nom_negocio, '')::varchar        AS negocio,
            COALESCE(CB.nom_bodega, 'Sin Bodega')::varchar AS bodega,
            COALESCE(E.nom_categoria, '')::varchar      AS categoria,
            COALESCE(F.nom_subcategoria, '')::varchar   AS subcategoria,
            CB.id_bodega                                AS id_bodega,
            A.id_articulo                               AS id_articulo,
            A.cod_articulo                              AS cod_articulo,
            A.nom_articulo                              AS nom_articulo,
            D.cod_unidad                                AS unidad,
            COALESCE(CB.imp_costo_unitario, 0)::numeric AS costo_unitario,
            A.id_impuesto                               AS id_impuesto
        FROM m_articulos A
        INNER JOIN m_negocios G ON A.id_negocio = G.id AND G.id_emp = param_id_emp
        LEFT JOIN (
            SELECT S.id_articulo, S.id_bodega, S.imp_costo_unitario, B.nom_bodega
            FROM s_costoxbodegas S
            INNER JOIN m_bodegas B ON S.id_bodega = B.id
        ) CB ON CB.id_articulo = A.id_articulo
        LEFT JOIN m_unidades D ON A.id_unidad = D.id
        LEFT JOIN m_categorias E ON A.id_categoria = E.id
        LEFT JOIN m_subcategorias F ON A.id_subcategoria = F.id
        WHERE (param_bodega_id = 0 OR CB.id_bodega = param_bodega_id)
          AND (param_negocio_id = 0 OR A.id_negocio = param_negocio_id)
          AND (param_categoria_id = 0 OR A.id_categoria = param_categoria_id)
          AND (param_subcategoria_id = 0 OR A.id_subcategoria = param_subcategoria_id)
          AND (param_articulos IS NULL OR array_length(param_articulos, 1) IS NULL OR A.id_articulo = ANY(param_articulos))
        ORDER BY COALESCE(CB.nom_bodega, 'Sin Bodega'), A.cod_articulo, A.id_articulo
        LIMIT CASE WHEN param_incluir_limite THEN param_limit END
        OFFSET CASE WHEN param_incluir_limite THEN param_pagina ELSE 0 END
    )
    SELECT
        P.negocio, P.bodega, P.categoria, P.subcategoria,
        COALESCE(P.id_bodega, 0),
        P.id_articulo, P.cod_articulo, P.nom_articulo, P.unidad,
        EX.cant,
        P.costo_unitario,
        COALESCE(v_lista, 0),
        PR.sin_iva,
        PR.con_iva,
        -- Utilidad contra el precio CON IVA; % utilidad = utilidad / precio con IVA (margen)
        CASE WHEN PR.con_iva IS NOT NULL AND P.costo_unitario > 0
             THEN PR.con_iva - P.costo_unitario END,
        CASE WHEN PR.con_iva IS NOT NULL AND P.costo_unitario > 0
             THEN ROUND((PR.con_iva - P.costo_unitario) / PR.con_iva * 100, 2) END,
        EX.cant * P.costo_unitario,
        CASE WHEN PR.con_iva IS NOT NULL THEN EX.cant * PR.con_iva END,
        CASE WHEN PR.con_iva IS NOT NULL AND P.costo_unitario > 0
             THEN EX.cant * (PR.con_iva - P.costo_unitario) END
    FROM pagina P
    LEFT JOIN LATERAL (
        SELECT CASE WHEN P.id_bodega IS NULL THEN 0
                    ELSE public.stock_existencia(param_id_emp, P.id_bodega, P.id_articulo) END AS cant
    ) EX ON true
    LEFT JOIN s_precioxarticulo SP ON SP.id_lista = v_lista AND SP.id_articulo = P.id_articulo
    LEFT JOIN m_impuesto I ON I.id = P.id_impuesto
    LEFT JOIN LATERAL (
        SELECT
            CASE WHEN NULLIF(SP.precio_venta, 0) IS NULL THEN NULL
                 WHEN v_incluye_iva THEN ROUND(SP.precio_venta / (1 + COALESCE(I.porc_tasa, 0) / 100.0), 2)
                 ELSE SP.precio_venta END AS sin_iva,
            CASE WHEN NULLIF(SP.precio_venta, 0) IS NULL THEN NULL
                 WHEN v_incluye_iva THEN SP.precio_venta
                 ELSE ROUND(SP.precio_venta * (1 + COALESCE(I.porc_tasa, 0) / 100.0), 2) END AS con_iva
    ) PR ON true
    ORDER BY P.bodega, P.cod_articulo, P.id_articulo;
END;
$function$;


-- 2. monitorstock_valoracion_kpi
--    Misma base que la vista (una sola fuente de verdad): suma lo mismo que el
--    usuario ve en las filas. Si la medicion a 450k filas lo exige, se cambia
--    la cantidad del KPI por s_costoxbodegas.cantidad (ver spec, "Rendimiento").
DROP FUNCTION IF EXISTS public.monitorstock_valoracion_kpi(integer, integer, integer, integer, integer, integer[]);

CREATE FUNCTION public.monitorstock_valoracion_kpi(
    param_id_emp integer,
    param_bodega_id integer,
    param_negocio_id integer,
    param_categoria_id integer,
    param_subcategoria_id integer,
    param_articulos integer[] DEFAULT NULL::integer[])
 RETURNS TABLE(
    totalarticulos integer,
    valortotal numeric,
    valorventa numeric,
    utilidadtotal numeric,
    sinprecio integer)
 LANGUAGE plpgsql
AS $function$
BEGIN
    RETURN QUERY
    SELECT
        CAST(COUNT(*) AS integer),
        COALESCE(SUM(V.valor_total), 0),
        COALESCE(SUM(V.valor_venta), 0),
        COALESCE(SUM(V.utilidad_total), 0),
        CAST(COUNT(*) FILTER (WHERE V.precio_sin_iva IS NULL) AS integer)
    FROM public.monitorstock_valoracion_vista1(
        param_id_emp, param_bodega_id, param_negocio_id, param_categoria_id,
        param_subcategoria_id, 0, 0, param_articulos, false) V;
END;
$function$;
"""

_VIEJAS = [
"""
CREATE OR REPLACE FUNCTION public.monitorstock_valoracion_vista1(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_limit integer, param_pagina integer, param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(negocio character varying, bodega character varying, categoria character varying, subcategoria character varying, id_bodega integer, id_articulo integer, cod_articulo character varying, nom_articulo character varying, unidad character varying, cantidad integer, costo_unitario numeric, id_lista integer, precio_sin_iva numeric, precio_con_iva numeric, utilidad_unitaria numeric, markup numeric, valor_total numeric, valor_venta numeric, utilidad_total numeric)
 LANGUAGE plpgsql
AS $function$
#variable_conflict use_column
DECLARE
    v_lista integer;
    v_incluye_iva boolean;
BEGIN
    SELECT L.id_lista INTO v_lista
    FROM m_listaprecio L
    WHERE L.id_emp = param_id_emp AND L.es_general = true AND L.activo = true
    ORDER BY L.id_lista
    LIMIT 1;

    SELECT COALESCE(C.precio_incluye_iva, false) INTO v_incluye_iva
    FROM m_confcomercial C
    WHERE C.id_emp = param_id_emp;
    v_incluye_iva := COALESCE(v_incluye_iva, false);

    RETURN QUERY
    WITH pagina AS (
        SELECT
            COALESCE(G.nom_negocio, '')::varchar        AS negocio,
            COALESCE(CB.nom_bodega, 'Sin Bodega')::varchar AS bodega,
            COALESCE(E.nom_categoria, '')::varchar      AS categoria,
            COALESCE(F.nom_subcategoria, '')::varchar   AS subcategoria,
            CB.id_bodega                                AS id_bodega,
            A.id_articulo                               AS id_articulo,
            A.cod_articulo                              AS cod_articulo,
            A.nom_articulo                              AS nom_articulo,
            D.cod_unidad                                AS unidad,
            COALESCE(CB.imp_costo_unitario, 0)::numeric AS costo_unitario,
            A.id_impuesto                               AS id_impuesto
        FROM m_articulos A
        INNER JOIN m_negocios G ON A.id_negocio = G.id AND G.id_emp = param_id_emp
        LEFT JOIN (
            SELECT S.id_articulo, S.id_bodega, S.imp_costo_unitario, B.nom_bodega
            FROM s_costoxbodegas S
            INNER JOIN m_bodegas B ON S.id_bodega = B.id
        ) CB ON CB.id_articulo = A.id_articulo
        LEFT JOIN m_unidades D ON A.id_unidad = D.id
        LEFT JOIN m_categorias E ON A.id_categoria = E.id
        LEFT JOIN m_subcategorias F ON A.id_subcategoria = F.id
        WHERE (param_bodega_id = 0 OR CB.id_bodega = param_bodega_id)
          AND (param_negocio_id = 0 OR A.id_negocio = param_negocio_id)
          AND (param_categoria_id = 0 OR A.id_categoria = param_categoria_id)
          AND (param_subcategoria_id = 0 OR A.id_subcategoria = param_subcategoria_id)
          AND (param_articulos IS NULL OR array_length(param_articulos, 1) IS NULL OR A.id_articulo = ANY(param_articulos))
        ORDER BY COALESCE(CB.nom_bodega, 'Sin Bodega'), A.cod_articulo, A.id_articulo
        LIMIT CASE WHEN param_incluir_limite THEN param_limit END
        OFFSET CASE WHEN param_incluir_limite THEN param_pagina ELSE 0 END
    )
    SELECT
        P.negocio, P.bodega, P.categoria, P.subcategoria,
        COALESCE(P.id_bodega, 0),
        P.id_articulo, P.cod_articulo, P.nom_articulo, P.unidad,
        EX.cant,
        P.costo_unitario,
        COALESCE(v_lista, 0),
        PR.sin_iva,
        PR.con_iva,
        CASE WHEN PR.sin_iva IS NOT NULL AND P.costo_unitario > 0
             THEN PR.sin_iva - P.costo_unitario END,
        CASE WHEN PR.sin_iva IS NOT NULL AND P.costo_unitario > 0
             THEN ROUND((PR.sin_iva - P.costo_unitario) / P.costo_unitario * 100, 2) END,
        EX.cant * P.costo_unitario,
        CASE WHEN PR.sin_iva IS NOT NULL THEN EX.cant * PR.sin_iva END,
        CASE WHEN PR.sin_iva IS NOT NULL AND P.costo_unitario > 0
             THEN EX.cant * (PR.sin_iva - P.costo_unitario) END
    FROM pagina P
    LEFT JOIN LATERAL (
        SELECT CASE WHEN P.id_bodega IS NULL THEN 0
                    ELSE public.stock_existencia(param_id_emp, P.id_bodega, P.id_articulo) END AS cant
    ) EX ON true
    LEFT JOIN s_precioxarticulo SP ON SP.id_lista = v_lista AND SP.id_articulo = P.id_articulo
    LEFT JOIN m_impuesto I ON I.id = P.id_impuesto
    LEFT JOIN LATERAL (
        SELECT
            CASE WHEN NULLIF(SP.precio_venta, 0) IS NULL THEN NULL
                 WHEN v_incluye_iva THEN ROUND(SP.precio_venta / (1 + COALESCE(I.porc_tasa, 0) / 100.0), 2)
                 ELSE SP.precio_venta END AS sin_iva,
            CASE WHEN NULLIF(SP.precio_venta, 0) IS NULL THEN NULL
                 WHEN v_incluye_iva THEN SP.precio_venta
                 ELSE ROUND(SP.precio_venta * (1 + COALESCE(I.porc_tasa, 0) / 100.0), 2) END AS con_iva
    ) PR ON true
    ORDER BY P.bodega, P.cod_articulo, P.id_articulo;
END;
$function$

""",
"""
CREATE OR REPLACE FUNCTION public.monitorstock_valoracion_kpi(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_articulos integer[] DEFAULT NULL::integer[])
 RETURNS TABLE(totalarticulos integer, valortotal numeric, valorventa numeric, utilidadtotal numeric, sinprecio integer)
 LANGUAGE plpgsql
AS $function$
BEGIN
    RETURN QUERY
    SELECT
        CAST(COUNT(*) AS integer),
        COALESCE(SUM(V.valor_total), 0),
        COALESCE(SUM(V.valor_venta), 0),
        COALESCE(SUM(V.utilidad_total), 0),
        CAST(COUNT(*) FILTER (WHERE V.precio_sin_iva IS NULL) AS integer)
    FROM public.monitorstock_valoracion_vista1(
        param_id_emp, param_bodega_id, param_negocio_id, param_categoria_id,
        param_subcategoria_id, 0, 0, param_articulos, false) V;
END;
$function$

""",
]

_DROPS = [
    "DROP FUNCTION IF EXISTS public.monitorstock_valoracion_kpi(integer, integer, integer, integer, integer, integer[])",
    "DROP FUNCTION IF EXISTS public.monitorstock_valoracion_vista1(integer, integer, integer, integer, integer, integer, integer, integer[], boolean)",
]


def upgrade() -> None:
    for sentencia in _DROPS:
        op.execute(sentencia)
    op.execute(_NUEVAS)


def downgrade() -> None:
    for sentencia in _DROPS:
        op.execute(sentencia)
    for definicion in _VIEJAS:
        op.execute(definicion)
