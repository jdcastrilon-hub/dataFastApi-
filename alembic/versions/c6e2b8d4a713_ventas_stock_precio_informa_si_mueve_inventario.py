"""ventas: ventadisponiblexbodega y ventas_obtener_stock_precio_masivo informan si el articulo mueve inventario

Revision ID: c6e2b8d4a713
Revises: a3c7e1f95b24
Create Date: 2026-11-21 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md (paso 2, pantalla de venta)

Las pantallas de venta (directa y POS) toman de estas dos funciones el stock y el precio de cada linea. Se
agrega la columna maneja_inventario (false = servicio, ver stock_articulo_mueve_inventario) para que el
formulario no pida ni valide stock en las lineas de servicio, tanto al elegir el articulo como al recalcular
al cambiar bodega/estado/lista y al abrir una venta guardada.

Cambia el tipo de retorno: DROP + CREATE. El downgrade restaura las definiciones anteriores.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'c6e2b8d4a713'
down_revision = 'a3c7e1f95b24'
branch_labels = None
depends_on = None


_DISPONIBLE_NUEVO = """
CREATE OR REPLACE FUNCTION public.ventadisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer, param_id_lista integer DEFAULT 0)
 RETURNS TABLE(stock integer, precio numeric, impuesto integer, porcentaje numeric, maneja_inventario boolean)
 LANGUAGE plpgsql
AS $function$

        DECLARE
            v_stock integer;
            v_precio numeric;
            v_impuesto integer;
            v_porcentaje numeric;
            v_incluye_iva boolean;
        BEGIN

            select cantidad from s_stkbodegas INTO v_stock
            where id_bodega=param_bodega_id
            and id_estado=param_estado_id
            and id_articulo=param_articulo_id
            and id_codbarra=param_id_codbarra;

            select id_impuesto,B.porc_tasa from m_articulos A
            inner join m_impuesto B on A.id_impuesto=B.id
            INTO v_impuesto,v_porcentaje
            where id_articulo=param_articulo_id;

            -- Precio real: primero intenta la lista pedida (si vino alguna,
            -- 0 = ninguna todavia resuelta por el llamador); si esa lista no
            -- tiene precio cargado para el articulo, cae a la lista general
            -- activa de la empresa duena del articulo (m_articulos.id_emp).
            IF param_id_lista > 0 THEN
                SELECT precio_venta INTO v_precio
                FROM s_precioxarticulo
                WHERE id_lista = param_id_lista AND id_articulo = param_articulo_id;
            END IF;

            IF v_precio IS NULL THEN
                SELECT S.precio_venta INTO v_precio
                FROM s_precioxarticulo S
                INNER JOIN m_listaprecio L ON L.id_lista = S.id_lista
                INNER JOIN m_articulos A ON A.id_articulo = S.id_articulo
                WHERE S.id_articulo = param_articulo_id
                  AND L.es_general = true AND L.activo = true
                  AND L.id_emp = A.id_emp;
            END IF;

            -- La venta trabaja siempre con precio NETO (suma el IVA encima). Si la
            -- empresa guarda sus listas CON IVA (m_confcomercial.precio_incluye_iva),
            -- se desglosa aca con la tarifa del articulo - asi ningun formulario de
            -- venta ni devolucion tiene que saber como esta guardada la lista.
            SELECT C.precio_incluye_iva INTO v_incluye_iva
            FROM m_confcomercial C
            INNER JOIN m_articulos A ON A.id_emp = C.id_emp
            WHERE A.id_articulo = param_articulo_id;

            IF v_precio IS NOT NULL AND COALESCE(v_incluye_iva, false) THEN
                v_precio := ROUND(v_precio / (1 + COALESCE(v_porcentaje, 0) / 100.0), 4);
            END IF;

            RETURN QUERY
            SELECT
                COALESCE(v_stock, 0),
                COALESCE(v_precio, 0),
                COALESCE(v_impuesto, 0),
                COALESCE(v_porcentaje, 0),
                -- false = servicio: la venta no le pide ni valida stock
                public.stock_articulo_mueve_inventario(param_articulo_id);

        END
        $function$

"""
_MASIVO_NUEVO = """
CREATE OR REPLACE FUNCTION public.ventas_obtener_stock_precio_masivo(p_cadena_articulos text, p_id_bodega integer, p_id_estado integer, p_id_lista integer DEFAULT 0)
 RETURNS TABLE(idarticulo integer, idcodbarra integer, stock integer, precio numeric, idimpuesto integer, porcentaje numeric, maneja_inventario boolean)
 LANGUAGE plpgsql
AS $function$
        BEGIN
            RETURN QUERY
            -- select * from ventas_obtener_stock_precio_masivo('10-17;4-5', 1, 1, 7)

            WITH Items_Separados AS (
                SELECT string_to_table(p_cadena_articulos, ';') AS pareja
            ),
            Items_Parsed AS (
                SELECT
                    split_part(pareja, '-', 1)::INTEGER AS v_id_art,
                    split_part(pareja, '-', 2)::INTEGER AS v_id_cod
                FROM Items_Separados
                WHERE pareja <> ''
            ),
            Base AS (
                SELECT
                    A.v_id_art AS b_art,
                    A.v_id_cod AS b_cod,
                    COALESCE(B.cantidad, 0)::INTEGER AS b_stock,
                    -- Mismo criterio de resolucion de precio que ventadisponiblexbodega:
                    -- primero la lista pedida, si no tiene precio cae a la general activa
                    -- de la empresa duena del articulo.
                    COALESCE(
                        (SELECT S.precio_venta FROM s_precioxarticulo S
                         WHERE S.id_lista = p_id_lista AND S.id_articulo = A.v_id_art),
                        (SELECT S2.precio_venta FROM s_precioxarticulo S2
                         INNER JOIN m_listaprecio L ON L.id_lista = S2.id_lista
                         INNER JOIN m_articulos AR ON AR.id_articulo = S2.id_articulo
                         WHERE S2.id_articulo = A.v_id_art
                           AND L.es_general = true AND L.activo = true
                           AND L.id_emp = AR.id_emp),
                        0
                    )::NUMERIC AS b_precio,
                    COALESCE(M.id_impuesto, 0)::INTEGER AS b_impuesto,
                    COALESCE(IMP.porc_tasa, 0)::NUMERIC AS b_porc,
                    COALESCE(CC.precio_incluye_iva, false) AS b_incluye_iva
                FROM Items_Parsed A
                LEFT JOIN s_stkbodegas B ON B.id_bodega = p_id_bodega AND B.id_estado = p_id_estado
                    AND B.id_articulo = A.v_id_art AND B.id_codbarra = A.v_id_cod
                LEFT JOIN m_articulos M ON M.id_articulo = A.v_id_art
                LEFT JOIN m_impuesto IMP ON IMP.id = M.id_impuesto
                LEFT JOIN m_confcomercial CC ON CC.id_emp = M.id_emp
            )
            -- Misma regla que ventadisponiblexbodega: la venta siempre recibe el
            -- precio NETO; si la lista es con IVA se desglosa con la tarifa del articulo.
            SELECT
                Base.b_art,
                Base.b_cod,
                Base.b_stock,
                CASE WHEN Base.b_incluye_iva AND Base.b_precio > 0
                     THEN ROUND(Base.b_precio / (1 + Base.b_porc / 100.0), 4)
                     ELSE Base.b_precio
                END::NUMERIC,
                Base.b_impuesto,
                Base.b_porc,
                -- false = servicio: la venta no le pide ni valida stock
                public.stock_articulo_mueve_inventario(Base.b_art)
            FROM Base;
        END;
        $function$

"""
_DISPONIBLE_ANTERIOR = """
CREATE OR REPLACE FUNCTION public.ventadisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer, param_id_lista integer DEFAULT 0)
 RETURNS TABLE(stock integer, precio numeric, impuesto integer, porcentaje numeric)
 LANGUAGE plpgsql
AS $function$

        DECLARE
            v_stock integer;
            v_precio numeric;
            v_impuesto integer;
            v_porcentaje numeric;
            v_incluye_iva boolean;
        BEGIN

            select cantidad from s_stkbodegas INTO v_stock
            where id_bodega=param_bodega_id
            and id_estado=param_estado_id
            and id_articulo=param_articulo_id
            and id_codbarra=param_id_codbarra;

            select id_impuesto,B.porc_tasa from m_articulos A
            inner join m_impuesto B on A.id_impuesto=B.id
            INTO v_impuesto,v_porcentaje
            where id_articulo=param_articulo_id;

            -- Precio real: primero intenta la lista pedida (si vino alguna,
            -- 0 = ninguna todavia resuelta por el llamador); si esa lista no
            -- tiene precio cargado para el articulo, cae a la lista general
            -- activa de la empresa duena del articulo (m_articulos.id_emp).
            IF param_id_lista > 0 THEN
                SELECT precio_venta INTO v_precio
                FROM s_precioxarticulo
                WHERE id_lista = param_id_lista AND id_articulo = param_articulo_id;
            END IF;

            IF v_precio IS NULL THEN
                SELECT S.precio_venta INTO v_precio
                FROM s_precioxarticulo S
                INNER JOIN m_listaprecio L ON L.id_lista = S.id_lista
                INNER JOIN m_articulos A ON A.id_articulo = S.id_articulo
                WHERE S.id_articulo = param_articulo_id
                  AND L.es_general = true AND L.activo = true
                  AND L.id_emp = A.id_emp;
            END IF;

            -- La venta trabaja siempre con precio NETO (suma el IVA encima). Si la
            -- empresa guarda sus listas CON IVA (m_confcomercial.precio_incluye_iva),
            -- se desglosa aca con la tarifa del articulo - asi ningun formulario de
            -- venta ni devolucion tiene que saber como esta guardada la lista.
            SELECT C.precio_incluye_iva INTO v_incluye_iva
            FROM m_confcomercial C
            INNER JOIN m_articulos A ON A.id_emp = C.id_emp
            WHERE A.id_articulo = param_articulo_id;

            IF v_precio IS NOT NULL AND COALESCE(v_incluye_iva, false) THEN
                v_precio := ROUND(v_precio / (1 + COALESCE(v_porcentaje, 0) / 100.0), 4);
            END IF;

            RETURN QUERY
            SELECT
                COALESCE(v_stock, 0),
                COALESCE(v_precio, 0),
                COALESCE(v_impuesto, 0),
                COALESCE(v_porcentaje, 0);

        END
        $function$

"""
_MASIVO_ANTERIOR = """
CREATE OR REPLACE FUNCTION public.ventas_obtener_stock_precio_masivo(p_cadena_articulos text, p_id_bodega integer, p_id_estado integer, p_id_lista integer DEFAULT 0)
 RETURNS TABLE(idarticulo integer, idcodbarra integer, stock integer, precio numeric, idimpuesto integer, porcentaje numeric)
 LANGUAGE plpgsql
AS $function$
        BEGIN
            RETURN QUERY
            -- select * from ventas_obtener_stock_precio_masivo('10-17;4-5', 1, 1, 7)

            WITH Items_Separados AS (
                SELECT string_to_table(p_cadena_articulos, ';') AS pareja
            ),
            Items_Parsed AS (
                SELECT
                    split_part(pareja, '-', 1)::INTEGER AS v_id_art,
                    split_part(pareja, '-', 2)::INTEGER AS v_id_cod
                FROM Items_Separados
                WHERE pareja <> ''
            ),
            Base AS (
                SELECT
                    A.v_id_art AS b_art,
                    A.v_id_cod AS b_cod,
                    COALESCE(B.cantidad, 0)::INTEGER AS b_stock,
                    -- Mismo criterio de resolucion de precio que ventadisponiblexbodega:
                    -- primero la lista pedida, si no tiene precio cae a la general activa
                    -- de la empresa duena del articulo.
                    COALESCE(
                        (SELECT S.precio_venta FROM s_precioxarticulo S
                         WHERE S.id_lista = p_id_lista AND S.id_articulo = A.v_id_art),
                        (SELECT S2.precio_venta FROM s_precioxarticulo S2
                         INNER JOIN m_listaprecio L ON L.id_lista = S2.id_lista
                         INNER JOIN m_articulos AR ON AR.id_articulo = S2.id_articulo
                         WHERE S2.id_articulo = A.v_id_art
                           AND L.es_general = true AND L.activo = true
                           AND L.id_emp = AR.id_emp),
                        0
                    )::NUMERIC AS b_precio,
                    COALESCE(M.id_impuesto, 0)::INTEGER AS b_impuesto,
                    COALESCE(IMP.porc_tasa, 0)::NUMERIC AS b_porc,
                    COALESCE(CC.precio_incluye_iva, false) AS b_incluye_iva
                FROM Items_Parsed A
                LEFT JOIN s_stkbodegas B ON B.id_bodega = p_id_bodega AND B.id_estado = p_id_estado
                    AND B.id_articulo = A.v_id_art AND B.id_codbarra = A.v_id_cod
                LEFT JOIN m_articulos M ON M.id_articulo = A.v_id_art
                LEFT JOIN m_impuesto IMP ON IMP.id = M.id_impuesto
                LEFT JOIN m_confcomercial CC ON CC.id_emp = M.id_emp
            )
            -- Misma regla que ventadisponiblexbodega: la venta siempre recibe el
            -- precio NETO; si la lista es con IVA se desglosa con la tarifa del articulo.
            SELECT
                Base.b_art,
                Base.b_cod,
                Base.b_stock,
                CASE WHEN Base.b_incluye_iva AND Base.b_precio > 0
                     THEN ROUND(Base.b_precio / (1 + Base.b_porc / 100.0), 4)
                     ELSE Base.b_precio
                END::NUMERIC,
                Base.b_impuesto,
                Base.b_porc
            FROM Base;
        END;
        $function$

"""

_DROP_DISPONIBLE = "DROP FUNCTION public.ventadisponiblexbodega(integer, integer, integer, integer, integer)"
_DROP_MASIVO = "DROP FUNCTION public.ventas_obtener_stock_precio_masivo(text, integer, integer, integer)"


def upgrade() -> None:
    op.execute(_DROP_DISPONIBLE)
    op.execute(_DISPONIBLE_NUEVO)
    op.execute(_DROP_MASIVO)
    op.execute(_MASIVO_NUEVO)


def downgrade() -> None:
    op.execute(_DROP_MASIVO)
    op.execute(_MASIVO_ANTERIOR)
    op.execute(_DROP_DISPONIBLE)
    op.execute(_DISPONIBLE_ANTERIOR)
