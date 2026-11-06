"""identidad por capas: el ledger no depende del numero fiscal de la factura

El numero fiscal (serie + numero de la factura) puede llegar DESPUES de la venta cuando lo
asigna el proveedor de facturacion electronica. Para que los ledgers no dependan de el:

1. `p_stock` y `p_costos` de ventas y notas credito guardan como `nro_docum` el CODIGO UNICO
   (numero interno, siempre existe desde que se abre la pantalla) y no el numero fiscal; si el
   documento es historico (sin codigo) se conserva su `nro_docum`. La referencia a la factura
   origen de una nota (`nro_ref`) usa el mismo criterio. Tambien vuelve unico el par
   (empresa, documento, nro_docum), que con varias series era ambiguo.
2. Serie y numero de `t_facturas` / `t_notafactura` pasan a admitir NULL (numero fiscal pendiente).
3. `monitorstock_kardex` agrega la columna `factura` (serie + numero fiscal, o 'Pendiente'), tomada
   de la cabecera por `id_trans` (secuencia global): el kardex sigue mostrando la factura que el
   usuario reconoce aunque el ledger guarde el numero interno.
4. `monitoroperaciones_ventas_vista1` muestra 'Pendiente' cuando la factura aun no tiene numero.

Las definiciones de abajo salen de las rutinas VIVAS (no de migraciones anteriores), para que el
downgrade devuelva exactamente lo que habia.

Spec: docs/tecnica/specs/comercial/facturacion-electronica.md

Revision ID: c7e9a2d5b184
Revises: b6d8f1a3c947
Create Date: 2026-11-04 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'c7e9a2d5b184'
down_revision: Union[str, Sequence[str], None] = 'b6d8f1a3c947'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SP_VENTAPOS_ANTERIOR = r"""
CREATE OR REPLACE PROCEDURE public.sp_comercial_ventapos(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN

                    delete from td_abrirturno where id_referencia=parm_trans;
                    delete from p_movimientocajas where id_trans=parm_trans;
                    delete from p_stock where id_trans=parm_trans;
                    delete from p_costos where id_trans=parm_trans;

                    INSERT INTO public.td_abrirturno(
                        id_turno, concepto, fecha, id_referencia, id_mediopago, importe, signo, vista)
                    SELECT f.id_turno, 'Factura', f.fecha_mod, f.id_trans, m.id_mediopago, m.importe, 1, f.vista
                    FROM t_facturas f
                    JOIN td_facturas_mediopago m ON m.id_emp = f.id_emp AND m.id_trans = f.id_trans
                    WHERE f.id_trans = parm_trans AND f.id_turno IS NOT NULL;

                    INSERT INTO public.p_movimientocajas(
                        id_trans, linea, id_emp, id_caja, id_mediopago, concepto, id_referencia, fec_doc, importe, signo, vista)
                    SELECT f.id_trans, m.linea, f.id_emp, f.id_caja, m.id_mediopago, 'Factura', f.id_trans, f.fec_doc, m.importe, 1, f.vista
                    FROM t_facturas f
                    JOIN td_facturas_mediopago m ON m.id_emp = f.id_emp AND m.id_trans = f.id_trans
                    WHERE f.id_trans = parm_trans AND f.id_turno IS NULL AND f.id_caja IS NOT NULL;

                    -- p_costos se inserta ANTES que p_stock: stock_actual lee la existencia fisica
                    -- (s_stkbodegas) y debe ser la de ANTES de esta venta.
                    insert into p_costos(
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo,
                        imp_costo_adicional, stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario,
                        vista, usuario_mod, fecha_mod)
                    select A.id_trans, B.linea, A.id_emp, A.id_bodega, 0 id_trans_ref, A.documento, A.nro_docum, null, null,
                        0 id_proveedor, A.fec_doc, B.id_articulo, B.cantidad, -1 signo,
                        COALESCE(D.imp_costo_unitario,0) imp_costo_actual,
                        COALESCE(D.imp_costo_unitario,0) imp_costo_nuevo,
                        0 imp_costo_adicional,
                        EX.cant stock_actual,
                        (EX.cant - B.cantidad) stock_nuevo,
                        cast((COALESCE(D.imp_costo_unitario,0) * B.cantidad) as numeric(20,2)) imp_costo_total,
                        cast(COALESCE(D.imp_costo_unitario,0) as numeric(20,0)) imp_costo_unitario,
                        A.vista, p_usuario, A.fecha_mod
                    from t_facturas A
                    inner join td_facturas B on A.id_trans=B.id_trans
                    left join s_costoxbodegas D on A.id_bodega=D.id_bodega and B.id_articulo=D.id_articulo
                    left join lateral (select public.stock_existencia(A.id_emp, A.id_bodega, B.id_articulo) as cant) EX on true
                    where A.id_trans=parm_trans;

                    insert into p_stock
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fec_doc,
                    b.id_articulo,b.id_codbarra,a.id_bodega,a.id_estado,B.id_lote,0 id_ubicacion,
                    B.cantidad,-1 signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_facturas A
                    inner join td_facturas B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans;

                END;
                $procedure$
"""

SP_VENTAPOS_NUEVO = r"""
CREATE OR REPLACE PROCEDURE public.sp_comercial_ventapos(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN

                    delete from td_abrirturno where id_referencia=parm_trans;
                    delete from p_movimientocajas where id_trans=parm_trans;
                    delete from p_stock where id_trans=parm_trans;
                    delete from p_costos where id_trans=parm_trans;

                    INSERT INTO public.td_abrirturno(
                        id_turno, concepto, fecha, id_referencia, id_mediopago, importe, signo, vista)
                    SELECT f.id_turno, 'Factura', f.fecha_mod, f.id_trans, m.id_mediopago, m.importe, 1, f.vista
                    FROM t_facturas f
                    JOIN td_facturas_mediopago m ON m.id_emp = f.id_emp AND m.id_trans = f.id_trans
                    WHERE f.id_trans = parm_trans AND f.id_turno IS NOT NULL;

                    INSERT INTO public.p_movimientocajas(
                        id_trans, linea, id_emp, id_caja, id_mediopago, concepto, id_referencia, fec_doc, importe, signo, vista)
                    SELECT f.id_trans, m.linea, f.id_emp, f.id_caja, m.id_mediopago, 'Factura', f.id_trans, f.fec_doc, m.importe, 1, f.vista
                    FROM t_facturas f
                    JOIN td_facturas_mediopago m ON m.id_emp = f.id_emp AND m.id_trans = f.id_trans
                    WHERE f.id_trans = parm_trans AND f.id_turno IS NULL AND f.id_caja IS NOT NULL;

                    -- p_costos se inserta ANTES que p_stock: stock_actual lee la existencia fisica
                    -- (s_stkbodegas) y debe ser la de ANTES de esta venta.
                    insert into p_costos(
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo,
                        imp_costo_adicional, stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario,
                        vista, usuario_mod, fecha_mod)
                    select A.id_trans, B.linea, A.id_emp, A.id_bodega, 0 id_trans_ref, A.documento, COALESCE(A.codigo_unico, A.nro_docum)::integer, null, null,
                        0 id_proveedor, A.fec_doc, B.id_articulo, B.cantidad, -1 signo,
                        COALESCE(D.imp_costo_unitario,0) imp_costo_actual,
                        COALESCE(D.imp_costo_unitario,0) imp_costo_nuevo,
                        0 imp_costo_adicional,
                        EX.cant stock_actual,
                        (EX.cant - B.cantidad) stock_nuevo,
                        cast((COALESCE(D.imp_costo_unitario,0) * B.cantidad) as numeric(20,2)) imp_costo_total,
                        cast(COALESCE(D.imp_costo_unitario,0) as numeric(20,0)) imp_costo_unitario,
                        A.vista, p_usuario, A.fecha_mod
                    from t_facturas A
                    inner join td_facturas B on A.id_trans=B.id_trans
                    left join s_costoxbodegas D on A.id_bodega=D.id_bodega and B.id_articulo=D.id_articulo
                    left join lateral (select public.stock_existencia(A.id_emp, A.id_bodega, B.id_articulo) as cant) EX on true
                    where A.id_trans=parm_trans;

                    insert into p_stock
                    select A.id_trans,A.id_emp,A.documento,COALESCE(A.codigo_unico, A.nro_docum)::integer,null,null,A.fec_doc,
                    b.id_articulo,b.id_codbarra,a.id_bodega,a.id_estado,B.id_lote,0 id_ubicacion,
                    B.cantidad,-1 signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_facturas A
                    inner join td_facturas B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans;

                END;
                $procedure$
"""

SP_DEVOLUCIONES_ANTERIOR = r"""
CREATE OR REPLACE PROCEDURE public.sp_ventas_devoluciones(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
        BEGIN
            DELETE FROM p_stock WHERE id_trans = parm_trans;

            INSERT INTO p_stock
            SELECT A.id_trans, A.id_emp, A.documento, A.nro_docum, C.documento, C.nro_docum, A.fec_doc,
                   B.id_articulo, B.id_codbarra, A.id_bodega, A.id_estado, B.id_lote, 0 id_ubicacion,
                   B.cantidad, 1 signo, null, A.vista, B.linea, 'Imp', A.fecha_mod, p_usuario
            FROM t_notafactura A
            INNER JOIN td_notafactura B ON A.id_trans = B.id_trans
            INNER JOIN t_facturas C ON A.id_trans_ref = C.id_trans AND A.id_emp = C.id_emp
            WHERE A.id_trans = parm_trans;
        END;
        $procedure$
"""

SP_DEVOLUCIONES_NUEVO = r"""
CREATE OR REPLACE PROCEDURE public.sp_ventas_devoluciones(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
        BEGIN
            DELETE FROM p_stock WHERE id_trans = parm_trans;

            INSERT INTO p_stock
            SELECT A.id_trans, A.id_emp, A.documento, COALESCE(A.codigo_unico, A.nro_docum)::integer, C.documento, COALESCE(C.codigo_unico, C.nro_docum)::integer, A.fec_doc,
                   B.id_articulo, B.id_codbarra, A.id_bodega, A.id_estado, B.id_lote, 0 id_ubicacion,
                   B.cantidad, 1 signo, null, A.vista, B.linea, 'Imp', A.fecha_mod, p_usuario
            FROM t_notafactura A
            INNER JOIN td_notafactura B ON A.id_trans = B.id_trans
            INNER JOIN t_facturas C ON A.id_trans_ref = C.id_trans AND A.id_emp = C.id_emp
            WHERE A.id_trans = parm_trans;
        END;
        $procedure$
"""

KARDEX_ANTERIOR = r"""
CREATE OR REPLACE FUNCTION public.monitorstock_kardex(param_id_emp integer, param_id_articulo integer, param_id_codbarra integer, param_id_bodega integer, param_fecha_inicial date, param_fecha_final date)
 RETURNS TABLE(fec_doc date, documento character varying, nro_docum integer, bodega character varying, estado character varying, tipo_movimiento character varying, cantidad integer, vista character varying, fecha_mod timestamp without time zone, usuario_mod character varying)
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
$function$
"""

KARDEX_NUEVO = r"""
CREATE OR REPLACE FUNCTION public.monitorstock_kardex(param_id_emp integer, param_id_articulo integer, param_id_codbarra integer, param_id_bodega integer, param_fecha_inicial date, param_fecha_final date)
 RETURNS TABLE(fec_doc date, documento character varying, nro_docum integer, bodega character varying, estado character varying, tipo_movimiento character varying, cantidad integer, vista character varying, fecha_mod timestamp without time zone, usuario_mod character varying, factura character varying)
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
        P.usuario_mod,
        (CASE WHEN F.id_trans IS NOT NULL THEN COALESCE(F.serie_docum || F.nro_docum::text, 'Pendiente')
              WHEN N.id_trans IS NOT NULL THEN COALESCE(N.serie_docum || N.nro_docum::text, 'Pendiente')
              ELSE NULL END)::character varying
    FROM p_stock P
    LEFT JOIN m_bodegas B ON P.id_bodega = B.id
    LEFT JOIN m_estados E ON P.id_estado = E.id
    LEFT JOIN t_facturas F ON F.id_emp = P.id_emp AND F.id_trans = P.id_trans
    LEFT JOIN t_notafactura N ON N.id_emp = P.id_emp AND N.id_trans = P.id_trans
    WHERE P.id_emp = param_id_emp
      AND P.id_articulo = param_id_articulo
      AND (param_id_codbarra = 0 OR P.id_codbarra = param_id_codbarra)
      AND (param_id_bodega = 0 OR P.id_bodega = param_id_bodega)
      AND (param_fecha_inicial IS NULL OR P.fec_doc >= param_fecha_inicial)
      AND (param_fecha_final IS NULL OR P.fec_doc <= param_fecha_final)
    ORDER BY P.fec_doc, P.id_trans, P.linea;
END;
$function$
"""

VISTA_VENTAS_ANTERIOR = r"""
CREATE OR REPLACE FUNCTION public.monitoroperaciones_ventas_vista1(param_id_emp integer, param_fecha_inicial date, param_fecha_final date, param_sucursal_id integer, param_caja_id integer, param_limit integer, param_pagina integer, param_tipos_documento text[] DEFAULT NULL::text[], param_solo_con_descuento boolean DEFAULT false, param_clientes integer[] DEFAULT NULL::integer[], param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(id_trans integer, nombre_sucursal character varying, tipo_documento character varying, factura text, fecha date, nombre_cliente character varying, nombre_caja character varying, importe numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'SELECT A.id_trans, S.nom_sucursal, COALESCE(MD.clase_docum, ''Sin Clasificar''), A.serie_docum || A.nro_docum::text, A.fec_doc, C.nom_cliente,
                CJ.nom_caja, A.imp_total
              FROM t_facturas A
              INNER JOIN m_sucursales S ON S.id = A.id_sucursal_emp
              INNER JOIN m_clientes C ON C.id_cliente = A.id_cliente
              LEFT JOIN m_documventas MD ON MD.id_emp = A.id_emp AND MD.id_sucursal_emp = A.id_sucursal_emp AND MD.documento = A.documento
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

    IF param_incluir_limite THEN
        v_sql := v_sql || ' ORDER BY A.id_trans DESC LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
    ELSE
        v_sql := v_sql || ' ORDER BY A.id_trans DESC';
    END IF;

    RETURN QUERY EXECUTE v_sql USING param_id_emp, param_fecha_inicial, param_fecha_final, param_tipos_documento, param_clientes, param_articulos;
END;
$function$
"""

VISTA_VENTAS_NUEVA = r"""
CREATE OR REPLACE FUNCTION public.monitoroperaciones_ventas_vista1(param_id_emp integer, param_fecha_inicial date, param_fecha_final date, param_sucursal_id integer, param_caja_id integer, param_limit integer, param_pagina integer, param_tipos_documento text[] DEFAULT NULL::text[], param_solo_con_descuento boolean DEFAULT false, param_clientes integer[] DEFAULT NULL::integer[], param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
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

    IF param_incluir_limite THEN
        v_sql := v_sql || ' ORDER BY A.id_trans DESC LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
    ELSE
        v_sql := v_sql || ' ORDER BY A.id_trans DESC';
    END IF;

    RETURN QUERY EXECUTE v_sql USING param_id_emp, param_fecha_inicial, param_fecha_final, param_tipos_documento, param_clientes, param_articulos;
END;
$function$
"""



def upgrade() -> None:
    for tabla in ("t_facturas", "t_notafactura"):
        op.alter_column(tabla, "nro_docum", nullable=True)
        op.alter_column(tabla, "serie_docum", nullable=True)

    op.execute(SP_VENTAPOS_NUEVO)
    op.execute(SP_DEVOLUCIONES_NUEVO)
    # El tipo de retorno cambia: CREATE OR REPLACE no alcanza
    op.execute("DROP FUNCTION IF EXISTS public.monitorstock_kardex(integer, integer, integer, integer, date, date)")
    op.execute(KARDEX_NUEVO)
    op.execute(VISTA_VENTAS_NUEVA)


def downgrade() -> None:
    op.execute(VISTA_VENTAS_ANTERIOR)
    op.execute("DROP FUNCTION IF EXISTS public.monitorstock_kardex(integer, integer, integer, integer, date, date)")
    op.execute(KARDEX_ANTERIOR)
    op.execute(SP_DEVOLUCIONES_ANTERIOR)
    op.execute(SP_VENTAPOS_ANTERIOR)

    # Solo se pueden volver a exigir si no quedaron facturas con numero pendiente
    for tabla in ("t_notafactura", "t_facturas"):
        op.execute(f"UPDATE {tabla} SET nro_docum = 0 WHERE nro_docum IS NULL")
        op.execute(f"UPDATE {tabla} SET serie_docum = '' WHERE serie_docum IS NULL")
        op.alter_column(tabla, "serie_docum", nullable=False)
        op.alter_column(tabla, "nro_docum", nullable=False)
