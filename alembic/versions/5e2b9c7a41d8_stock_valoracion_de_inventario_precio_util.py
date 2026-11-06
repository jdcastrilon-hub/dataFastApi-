"""stock valoracion de inventario: precio, utilidad y markup; kardex por articulo y bodega

Revision ID: 5e2b9c7a41d8
Revises: dfe9b9760a0e
Create Date: 2026-10-24 00:00:00.000000

Spec: docs/tecnica/specs/stock/valoracion-inventario.md
SQL de revision: docs/tecnica/specs/stock/valoracion-inventario_V1.sql

Solo funciones de lectura (ninguna tabla ni dato cambia):
- monitorstock_valoracion_vista1: cantidad desde stock_existencia, precio con y sin IVA de la
  lista general activa, utilidad, markup, valor de venta; orden estable; ids para las acciones.
- monitorstock_valoracion_kpi: suma sobre la misma funcion (el KPI coincide con las filas) y
  agrega valor a precio de venta y utilidad total.
- monitorstock_kardex: agrega id_emp (cierra una fuga entre empresas), todos los codigos de
  barra (id_codbarra = 0) y filtro por bodega.

Las tres cambian de firma o de tipo de retorno: DROP + CREATE. El downgrade restaura las
definiciones anteriores.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '5e2b9c7a41d8'
down_revision = 'dfe9b9760a0e'
branch_labels = None
depends_on = None


_NUEVAS = """
-- BORRADOR DE REVISION - Valoracion de Inventario (Monitor de Stock)
-- Spec: docs/tecnica/specs/stock/valoracion-inventario.md
-- NO aplicado. Se convierte en migracion Alembic (down_revision 0469e4c0c3ab)
-- una vez aprobado. Solo toca funciones de lectura: ningun dato ni tabla cambia.

-- ---------------------------------------------------------------------------
-- 1. monitorstock_valoracion_vista1
--    Cambia el tipo de retorno => DROP + CREATE.
--    * cantidad     : stock_existencia (existencia fisica, todos los estados)
--    * costo        : s_costoxbodegas.imp_costo_unitario (neto, por articulo x bodega)
--    * precio       : lista general ACTIVA de la empresa (m_listaprecio.es_general)
--                     0 / sin fila = "sin precio" (NULL)
--    * IVA          : tarifa del articulo (m_impuesto.porc_tasa); la marca
--                     m_confcomercial.precio_incluye_iva dice como esta guardada la lista
--    * orden estable (bodega, articulo): el original ordenaba solo por bodega y la
--      paginacion podia repetir/saltar filas dentro de la misma bodega
--    * paginar primero, calcular existencia/precio despues (solo la pagina visible)
-- ---------------------------------------------------------------------------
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
    markup numeric,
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
$function$;


-- ---------------------------------------------------------------------------
-- 2. monitorstock_valoracion_kpi
--    Misma base que la vista (una sola fuente de verdad): suma lo mismo que el
--    usuario ve en las filas. Si la medicion a 450k filas lo exige, se cambia
--    la cantidad del KPI por s_costoxbodegas.cantidad (ver spec, "Rendimiento").
-- ---------------------------------------------------------------------------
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


-- ---------------------------------------------------------------------------
-- 3. monitorstock_kardex
--    * param_id_emp (nuevo): cierra la fuga entre empresas - el kardex no filtraba
--    * param_id_codbarra = 0 -> todos los codigos de barra del articulo
--    * param_id_bodega   = 0 -> todas las bodegas (el Inventario sigue igual)
--    Orden: fecha, transaccion, linea (determinista).
-- ---------------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.monitorstock_kardex(integer, integer, date, date);

CREATE FUNCTION public.monitorstock_kardex(
    param_id_emp integer,
    param_id_articulo integer,
    param_id_codbarra integer,
    param_id_bodega integer,
    param_fecha_inicial date,
    param_fecha_final date)
 RETURNS TABLE(
    fec_doc date,
    documento character varying,
    nro_docum integer,
    bodega character varying,
    estado character varying,
    tipo_movimiento character varying,
    cantidad integer,
    vista character varying,
    fecha_mod timestamp without time zone,
    usuario_mod character varying)
 LANGUAGE plpgsql
AS $function$
BEGIN
    RETURN QUERY
    SELECT
        P.fec_doc,
        P.documento,
        P.nro_docum,
        COALESCE(B.nom_bodega, 'Sin Bodega')::character varying,
        COALESCE(E.cod_estado, '')::character varying,
        CASE WHEN P.signo >= 0 THEN 'Entrada' ELSE 'Salida' END::character varying,
        P.cantidad,
        P.vista,
        P.fecha_mod,
        P.usuario_mod
    FROM p_stock P
    LEFT JOIN m_bodegas B ON P.id_bodega = B.id
    LEFT JOIN m_estados E ON P.id_estado = E.id
    WHERE P.id_emp = param_id_emp
      AND P.id_articulo = param_id_articulo
      AND (param_id_codbarra = 0 OR P.id_codbarra = param_id_codbarra)
      AND (param_id_bodega = 0 OR P.id_bodega = param_id_bodega)
      AND (param_fecha_inicial IS NULL OR P.fec_doc >= param_fecha_inicial)
      AND (param_fecha_final IS NULL OR P.fec_doc <= param_fecha_final)
    ORDER BY P.fec_doc, P.id_trans, P.linea;
END;
$function$;
"""

_VIEJAS = [
"""
CREATE OR REPLACE FUNCTION public.monitorstock_valoracion_vista1(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_limit integer, param_pagina integer, param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(negocio character varying, bodega character varying, categoria character varying, subcategoria character varying, id_articulo integer, cod_articulo character varying, nom_articulo character varying, unidad character varying, cantidad integer, costo_unitario numeric, valor_total numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'select
			COALESCE(G.nom_negocio,'''')					as Negocio,
			COALESCE(CodigoBodega,''Sin Bodega'')			as NomBodega,
			COALESCE(E.nom_categoria,'''')					as categoria,
			COALESCE(F.nom_subcategoria,'''')					as subCategoria,
			a.id_articulo									as IdArticulo,
			a.cod_articulo                  				as CodArticulo,
			a.nom_articulo                 			    	as NomArticulo,
			D.cod_unidad									as Unidad,
			COALESCE(B.cantidad,0)         					as Cantidad,
			COALESCE(B.imp_costo_unitario,0)					as CostoUnitario,
			COALESCE(B.cantidad * B.imp_costo_unitario,0)		as ValorTotal
			from m_articulos A
			left join (
				SELECT A.id_bodega, B.cod_bodega, B.nom_bodega, B.nom_bodega as CodigoBodega,
				A.id_articulo, A.cantidad, A.imp_costo_unitario
				FROM s_costoxbodegas A
				INNER JOIN m_bodegas B on A.id_bodega=B.id) B on A.id_articulo=B.id_articulo
			left join m_unidades D on A.id_unidad=D.id
			left join m_categorias E on A.id_categoria=E.id
			left join m_subcategorias F on A.id_subcategoria=F.id
			left join m_negocios G on A.id_negocio=G.id
			where 1=1 AND G.id_emp = ' || param_id_emp;

    IF param_bodega_id <> 0 THEN
        v_sql := v_sql || ' AND B.id_bodega = ' || param_bodega_id;
    END IF;

	IF param_negocio_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_negocio = ' || param_negocio_id;
    END IF;

	IF param_categoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_categoria = ' || param_categoria_id;
    END IF;

	IF param_subcategoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_subcategoria = ' || param_subcategoria_id;
    END IF;

    v_sql := v_sql || ' AND ($1 IS NULL OR array_length($1,1) IS NULL OR A.id_articulo = ANY($1))';

    IF param_incluir_limite THEN
        v_sql := v_sql || ' ORDER BY B.CodigoBodega LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
    ELSE
        v_sql := v_sql || ' ORDER BY B.CodigoBodega';
    END IF;

    RETURN QUERY EXECUTE v_sql USING param_articulos;
END;
$function$

""",
"""
CREATE OR REPLACE FUNCTION public.monitorstock_valoracion_kpi(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_articulos integer[] DEFAULT NULL::integer[])
 RETURNS TABLE(totalarticulos integer, valortotal numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'select cast(count(*) as integer) totalarticulos, COALESCE(SUM(B.cantidad * B.imp_costo_unitario),0) as valortotal
			from m_articulos A
			left join (SELECT A.id_bodega, B.cod_bodega, B.nom_bodega, B.nom_bodega as CodigoBodega,
			A.id_articulo, A.cantidad, A.imp_costo_unitario
			FROM s_costoxbodegas A
			INNER JOIN m_bodegas B on A.id_bodega=B.id) B on A.id_articulo=B.id_articulo
			left join m_negocios G on A.id_negocio=G.id
			where 1=1 AND G.id_emp = ' || param_id_emp;

    IF param_bodega_id <> 0 THEN
        v_sql := v_sql || ' AND B.id_bodega = ' || param_bodega_id;
    END IF;

	IF param_negocio_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_negocio = ' || param_negocio_id;
    END IF;

	IF param_categoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_categoria = ' || param_categoria_id;
    END IF;

	IF param_subcategoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_subcategoria = ' || param_subcategoria_id;
    END IF;

    v_sql := v_sql || ' AND ($1 IS NULL OR array_length($1,1) IS NULL OR A.id_articulo = ANY($1))';

    RETURN QUERY EXECUTE v_sql USING param_articulos;
END;
$function$

""",
"""
CREATE OR REPLACE FUNCTION public.monitorstock_kardex(param_id_articulo integer, param_id_codbarra integer, param_fecha_inicial date, param_fecha_final date)
 RETURNS TABLE(fec_doc date, documento character varying, nro_docum integer, bodega character varying, estado character varying, tipo_movimiento character varying, cantidad integer, vista character varying, fecha_mod timestamp without time zone, usuario_mod character varying)
 LANGUAGE plpgsql
AS $function$
        BEGIN
            RETURN QUERY
            SELECT
                P.fec_doc,
                P.documento,
                P.nro_docum,
                COALESCE(B.nom_bodega, 'Sin Bodega')::character varying as bodega,
                COALESCE(E.cod_estado, '')::character varying as estado,
                CASE WHEN P.signo >= 0 THEN 'Entrada' ELSE 'Salida' END::character varying as tipo_movimiento,
                P.cantidad,
                P.vista,
                P.fecha_mod,
                P.usuario_mod
            FROM p_stock P
            LEFT JOIN m_bodegas B ON P.id_bodega = B.id
            LEFT JOIN m_estados E ON P.id_estado = E.id
            WHERE P.id_articulo = param_id_articulo
              AND P.id_codbarra = param_id_codbarra
              AND (param_fecha_inicial IS NULL OR P.fec_doc >= param_fecha_inicial)
              AND (param_fecha_final IS NULL OR P.fec_doc <= param_fecha_final)
            ORDER BY P.fec_doc, P.id_trans;
        END;
        $function$

""",
]

_DROP_NUEVAS = [
    "DROP FUNCTION IF EXISTS public.monitorstock_valoracion_kpi(integer, integer, integer, integer, integer, integer[])",
    "DROP FUNCTION IF EXISTS public.monitorstock_valoracion_vista1(integer, integer, integer, integer, integer, integer, integer, integer[], boolean)",
    "DROP FUNCTION IF EXISTS public.monitorstock_kardex(integer, integer, integer, integer, date, date)",
]

_DROP_VIEJAS = [
    "DROP FUNCTION IF EXISTS public.monitorstock_valoracion_kpi(integer, integer, integer, integer, integer, integer[])",
    "DROP FUNCTION IF EXISTS public.monitorstock_valoracion_vista1(integer, integer, integer, integer, integer, integer, integer, integer[], boolean)",
    "DROP FUNCTION IF EXISTS public.monitorstock_kardex(integer, integer, date, date)",
]


def upgrade() -> None:
    # La vista y el kardex ya traen su propio DROP en _NUEVAS; el KPI depende de la vista.
    op.execute("DROP FUNCTION IF EXISTS public.monitorstock_valoracion_kpi(integer, integer, integer, integer, integer, integer[])")
    op.execute(_NUEVAS)


def downgrade() -> None:
    for sentencia in _DROP_NUEVAS:
        op.execute(sentencia)
    for definicion in _VIEJAS:
        op.execute(definicion)
