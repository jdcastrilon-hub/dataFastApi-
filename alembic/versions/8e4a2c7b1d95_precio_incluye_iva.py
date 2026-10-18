"""m_confcomercial.precio_incluye_iva - marca unica por empresa de como se guardan los precios de lista

Revision ID: 8e4a2c7b1d95
Revises: 45a59824d91c
Create Date: 2026-10-08 00:00:00.000000

Los precios de las listas (s_precioxarticulo.precio_venta) no declaraban si
incluian IVA. La venta los trata como NETOS (suma el IVA encima), pero Compra
Directa los captura CON IVA (costo con IVA x markup) y los escribia tal cual en
la lista - la venta terminaba cobrando el IVA dos veces sobre esos precios.

Se agrega UNA marca por empresa (no por lista, para no tener listas mezcladas):
- precio_incluye_iva = false (default, comportamiento historico): la lista
  guarda precios NETOS.
- precio_incluye_iva = true: la lista guarda precios CON IVA incluido.

La marca se bloquea desde la app apenas la empresa tiene algun precio cargado
(un cambio silencioso reinterpretaria todos los precios y no hay forma de
"recalcularlos" a ciegas) - ver repository_confcomercial.

Quien escribe/lee la lista se adapta a la marca:
- sp_compradirecta: el precio de Compra Directa SIEMPRE se digita con IVA; al
  escribirlo en p_precios (y de ahi a la lista, via trigger) se convierte a neto
  si la marca es false (precio / (1 + tarifa de IVA de la linea de compra)).
- ventadisponiblexbodega y ventas_obtener_stock_precio_masivo (unica fuente de
  precio para Venta Directa y POS): devuelven SIEMPRE el precio NETO - si la
  lista es con IVA, lo desglosan con la tarifa del articulo. Asi los
  formularios de venta, el precio_unit guardado en td_facturas y las
  devoluciones siguen trabajando con precio neto, sin cambios.

Todas son CREATE OR REPLACE con la misma firma (sin DROP).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '8e4a2c7b1d95'
down_revision = '45a59824d91c'
branch_labels = None
depends_on = None


_SP_COMPRADIRECTA_NUEVO = """
CREATE OR REPLACE PROCEDURE public.sp_compradirecta(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying, IN p_id_lista integer DEFAULT NULL::integer)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    INSERT INTO public.m_artxcodigobarra(
                    id_articulo, id_codbarra, cod_barra, ref_barra, estado, registro_nuevo)
                    select id_articulo, id_codbarra, cod_barra, ref_barra, true, false
                    FROM public.td_comprasnewcodbarra where id_trans=parm_trans;

                    INSERT INTO public.m_lotes(id, id_articulo, codigo_lote, fec_vencimiento)
                    SELECT id_lote, id_articulo, codigo_lote, fec_vencimiento
                    FROM public.td_comprasnuevolote WHERE id_trans=parm_trans;

                    delete from p_stock where id_trans=parm_trans;
                    delete from p_costos where id_trans=parm_trans;
                    delete from p_precios where id_trans=parm_trans;

                    INSERT INTO public.p_costos(
                    id_trans, linea, id_emp,id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref, id_proveedor, fec_doc,
                    id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional, stock_actual, stock_nuevo,
                    imp_costo_total, imp_costo_unitario, vista, usuario_mod, fecha_mod)
                    select A.id_trans,B.linea,a.id_emp,A.id_bodega,0 id_trans_ref,A.documento,a.nro_docum,null,null,a.id_proveedor,A.fec_doc,
                    b.id_articulo,b.cantidad,1 signo,
                    COALESCE(D.imp_costo_unitario,0) imp_costo_actual,
                    B.costo_unit imp_costo_nuevo,
                    0 imp_costo_adicional,
                    COALESCE(D.cantidad, 0) stock_actual,
                    (B.cantidad+COALESCE(D.cantidad, 0)) stock_nuevo,
                    cast((B.costo_unit*B.cantidad) as numeric(20,2)) imp_costo_total,
                    cast(((COALESCE(D.cantidad,0)*COALESCE(D.imp_costo_unitario,0))+(B.costo_unit*B.cantidad))/NULLIF((B.cantidad+COALESCE(D.cantidad,0)),0) as numeric(20,0)) imp_costo_unitario,
                    A.vista, p_usuario, A.fecha_mod
                    from t_compras A
                    inner join td_compras B On a.id_trans=B.id_trans
                    inner join m_artxcodigobarra C on B.id_articulo=C.id_articulo and B.id_codbarra=C.id_codbarra
                    left join s_costoxbodegas D on A.id_bodega=D.id_bodega and B.id_articulo=D.id_articulo
                    where A.id_trans=parm_trans;

                    insert into p_stock
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fec_doc,
                    b.id_articulo,b.id_codbarra,a.id_bodega,a.id_estado,B.id_lote,0 id_ubicacion,
                    B.cantidad,1 signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_compras A
                    inner join td_compras B On a.id_trans=B.id_trans
                    inner join m_artxcodigobarra C on B.id_articulo=C.id_articulo and B.id_codbarra=C.id_codbarra
                    where A.id_trans=parm_trans;

                    -- El precio de Compra Directa SIEMPRE se digita con IVA incluido
                    -- (costo con IVA x markup). La lista lo guarda segun la marca de
                    -- la empresa (m_confcomercial.precio_incluye_iva): con IVA tal
                    -- cual, o neto = precio / (1 + tarifa de IVA de la linea).
                    INSERT INTO public.p_precios(
                    id_trans, linea, id_emp, id_lista, id_articulo,
                    precio_anterior, precio_nuevo, origen, usuario_mod, fecha_mod)
                    select A.id_trans, B.linea, A.id_emp, p_id_lista, B.id_articulo,
                    S.precio_venta,
                    CASE WHEN COALESCE(CC.precio_incluye_iva, false)
                         THEN B.imp_precio_vta
                         ELSE ROUND(B.imp_precio_vta / (1 + COALESCE(IMP.porc_tasa, 0) / 100.0), 2)
                    END,
                    'COMPRA_DIRECTA', p_usuario, A.fecha_mod
                    from t_compras A
                    inner join td_compras B on A.id_trans=B.id_trans
                    left join s_precioxarticulo S on S.id_lista=p_id_lista and S.id_articulo=B.id_articulo
                    left join m_confcomercial CC on CC.id_emp=A.id_emp
                    left join m_impuesto IMP on IMP.id=B.id_tasaimp1
                    where A.id_trans=parm_trans
                      and B.imp_precio_vta > 0
                      and p_id_lista is not null
                    order by B.linea;

                END;
                $procedure$
"""

_SP_COMPRADIRECTA_ANTERIOR = _SP_COMPRADIRECTA_NUEVO.replace(
    """                    -- El precio de Compra Directa SIEMPRE se digita con IVA incluido
                    -- (costo con IVA x markup). La lista lo guarda segun la marca de
                    -- la empresa (m_confcomercial.precio_incluye_iva): con IVA tal
                    -- cual, o neto = precio / (1 + tarifa de IVA de la linea).
""", ""
).replace(
    """                    S.precio_venta,
                    CASE WHEN COALESCE(CC.precio_incluye_iva, false)
                         THEN B.imp_precio_vta
                         ELSE ROUND(B.imp_precio_vta / (1 + COALESCE(IMP.porc_tasa, 0) / 100.0), 2)
                    END,
                    'COMPRA_DIRECTA'""",
    """                    S.precio_venta, B.imp_precio_vta, 'COMPRA_DIRECTA'"""
).replace(
    """                    left join m_confcomercial CC on CC.id_emp=A.id_emp
                    left join m_impuesto IMP on IMP.id=B.id_tasaimp1
""", ""
)

_VENTADISPONIBLE_NUEVO = """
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

_VENTADISPONIBLE_ANTERIOR = """
CREATE OR REPLACE FUNCTION public.ventadisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer, param_id_lista integer DEFAULT 0)
 RETURNS TABLE(stock integer, precio numeric, impuesto integer, porcentaje numeric)
 LANGUAGE plpgsql
AS $function$

        DECLARE
            v_stock integer;
            v_precio numeric(20,2);
            v_impuesto integer;
            v_porcentaje numeric;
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

            RETURN QUERY
            SELECT
                COALESCE(v_stock, 0),
                COALESCE(v_precio, 0),
                COALESCE(v_impuesto, 0),
                COALESCE(v_porcentaje, 0);

        END
        $function$
"""

_MASIVO_NUEVO = """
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
            )
            SELECT
                A.v_id_art,
                A.v_id_cod,
                COALESCE(B.cantidad, 0)::INTEGER AS stock,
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
                )::NUMERIC AS precio,
                COALESCE(M.id_impuesto, 0)::INTEGER AS idimpuesto,
                COALESCE(IMP.porc_tasa, 0)::NUMERIC AS porcentaje
            FROM Items_Parsed A
            LEFT JOIN s_stkbodegas B ON B.id_bodega = p_id_bodega AND B.id_estado = p_id_estado
                AND B.id_articulo = A.v_id_art AND B.id_codbarra = A.v_id_cod
            LEFT JOIN m_articulos M ON M.id_articulo = A.v_id_art
            LEFT JOIN m_impuesto IMP ON IMP.id = M.id_impuesto;
        END;
        $function$
"""


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.m_confcomercial
        ADD COLUMN precio_incluye_iva boolean NOT NULL DEFAULT false;
    """)
    op.execute(_SP_COMPRADIRECTA_NUEVO)
    op.execute(_VENTADISPONIBLE_NUEVO)
    op.execute(_MASIVO_NUEVO)


def downgrade() -> None:
    op.execute(_MASIVO_ANTERIOR)
    op.execute(_VENTADISPONIBLE_ANTERIOR)
    op.execute(_SP_COMPRADIRECTA_ANTERIOR)
    op.execute("ALTER TABLE public.m_confcomercial DROP COLUMN IF EXISTS precio_incluye_iva")
