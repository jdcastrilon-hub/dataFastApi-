"""stock M3 unidades de costo desde stock_existencia

Revision ID: 0469e4c0c3ab
Revises: cda7f4a00f8f
Create Date: 2026-10-23 18:55:43.244089

Spec: docs/tecnica/specs/stock/disponibilidad-y-valoracion-por-estado.md (fase M3)
Requiere M1, el renombre y M2 (stock_existencia).

Los 6 procedimientos que escriben p_costos con stock_actual/stock_nuevo leian las unidades del
saldo de costos (s_costoxbodegas.cantidad), que se actualiza con el stock_nuevo calculado por el
propio procedimiento: un circuito cerrado que heredaba y propagaba cualquier descuadre. Ahora
leen la existencia fisica total con stock_existencia(empresa, bodega, articulo):

  sp_compradirecta, sp_stock_impacto_ajustestock, sp_stock_impacto_cargastock,
  sp_stock_impacto_trasladobodega (origen y destino), sp_comercial_ventapos (venta POS y directa),
  sp_compras_devoluciones (antes: solo la fila de un estado y un codigo de barra).

sp_comercial_ventapos ademas invierte el orden: p_costos antes que p_stock (stock_existencia lee
s_stkbodegas, que ya incluiria la venta si p_stock se insertara primero).

Objetos nuevos: stock_cuadre_costos(empresa) detecta pares donde el saldo de costos no coincide
con la existencia; sp_stock_reparar_cuadre_costos(empresa) los corrige a mano (no se ejecuta aqui).

No toca: nota credito (sp_ventas_devoluciones) ni sp_ajustecostos (ya lee la suma de s_stkbodegas).
Las rutinas estaban guardadas con CRLF; aqui se normalizan a LF (sin efecto en plpgsql).
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0469e4c0c3ab'
down_revision: Union[str, Sequence[str], None] = 'cda7f4a00f8f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SQL_UPGRADE = [
    r"""CREATE OR REPLACE FUNCTION public.stock_cuadre_costos(p_id_emp integer)
RETURNS TABLE (id_bodega integer, id_articulo integer, cant_costos integer, cant_stock integer, diferencia integer)
LANGUAGE sql
STABLE
AS $function$
    -- Invariante: la cantidad del saldo de costos (s_costoxbodegas) debe ser igual a la
    -- existencia fisica (suma de s_stkbodegas). Devuelve solo los pares que no cuadran.
    SELECT COALESCE(c.id_bodega, s.id_bodega),
           COALESCE(c.id_articulo, s.id_articulo),
           COALESCE(c.cantidad, 0)::integer,
           COALESCE(s.cant, 0)::integer,
           (COALESCE(c.cantidad, 0) - COALESCE(s.cant, 0))::integer
    FROM (SELECT cb.id_bodega, cb.id_articulo, cb.cantidad
          FROM public.s_costoxbodegas cb
          INNER JOIN public.m_bodegas b ON b.id = cb.id_bodega
          WHERE b.id_emp = p_id_emp) c
    FULL JOIN (SELECT sk.id_bodega, sk.id_articulo, SUM(sk.cantidad) AS cant
               FROM public.s_stkbodegas sk
               WHERE sk.id_emp = p_id_emp
               GROUP BY sk.id_bodega, sk.id_articulo) s
           ON s.id_bodega = c.id_bodega AND s.id_articulo = c.id_articulo
    WHERE COALESCE(c.cantidad, 0) <> COALESCE(s.cant, 0)
    ORDER BY 1, 2
$function$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_stock_reparar_cuadre_costos(IN p_id_emp integer)
LANGUAGE plpgsql
AS $procedure$
BEGIN
    -- Reparacion manual (no la ejecuta ninguna migracion): lleva la cantidad del saldo de
    -- costos a la existencia fisica en los pares que stock_cuadre_costos reporta. Solo toca
    -- la cantidad, nunca el costo unitario (no hay forma de reconstruirlo sin historial).
    -- Los pares con stock pero sin fila en s_costoxbodegas no se tocan (no tienen costo).
    UPDATE public.s_costoxbodegas c
    SET cantidad = q.cant_stock
    FROM public.stock_cuadre_costos(p_id_emp) q
    WHERE c.id_bodega = q.id_bodega
      AND c.id_articulo = q.id_articulo;
END;
$procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_compradirecta(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying, IN p_id_lista integer DEFAULT NULL::integer)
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
                    EX.cant stock_actual,
                    (B.cantidad+EX.cant) stock_nuevo,
                    cast((B.costo_unit*B.cantidad) as numeric(20,2)) imp_costo_total,
                    cast(((EX.cant*COALESCE(D.imp_costo_unitario,0))+(B.costo_unit*B.cantidad))/NULLIF((B.cantidad+EX.cant),0) as numeric(20,0)) imp_costo_unitario,
                    A.vista, p_usuario, A.fecha_mod
                    from t_compras A
                    inner join td_compras B On a.id_trans=B.id_trans
                    inner join m_artxcodigobarra C on B.id_articulo=C.id_articulo and B.id_codbarra=C.id_codbarra
                    left join s_costoxbodegas D on A.id_bodega=D.id_bodega and B.id_articulo=D.id_articulo
                    -- Unidades = existencia fisica total (todos los estados y codigos de barra), no la
                    -- cantidad del saldo de costos: asi un descuadre no contamina el costo promedio.
                    left join lateral (select public.stock_existencia(A.id_emp, A.id_bodega, B.id_articulo) as cant) EX on true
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
                    left join m_articulos ART on ART.id_articulo=B.id_articulo
                    left join m_impuesto IMP on IMP.id=ART.id_impuesto
                    where A.id_trans=parm_trans
                      and B.imp_precio_vta > 0
                      and p_id_lista is not null
                    order by B.linea;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_ajustestock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    INSERT INTO public.m_lotes(id, id_articulo, codigo_lote, fec_vencimiento)
                    SELECT id_lote, id_articulo, codigo_lote, fec_vencimiento
                    FROM public.td_ajustestocknuevolote WHERE id_trans=parm_trans;

                    delete from p_stock where id_trans=parm_trans;
                    delete from p_costos where id_trans=parm_trans;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega, 0, A.documento, A.nro_docum, NULL, NULL,
                        0, A.fecha_movimiento, B.id_articulo, B.cantidad, C.signo,
                        COALESCE(D.imp_costo_unitario, 0),
                        COALESCE(D.imp_costo_unitario, 0),
                        0,
                        EX.cant,
                        (EX.cant + (B.cantidad * C.signo)),
                        CAST((B.cantidad * COALESCE(D.imp_costo_unitario, 0)) AS numeric(20,2)),
                        CAST(COALESCE(D.imp_costo_unitario, 0) AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_ajustestock A
                    INNER JOIN td_ajustestock B ON A.id_trans = B.id_trans
                    INNER JOIN m_motivoajuste C ON A.id_motivo = C.id
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega = D.id_bodega AND B.id_articulo = D.id_articulo
            -- Unidades = existencia fisica total (ver stock_existencia), no la cantidad del saldo de costos
            LEFT JOIN LATERAL (SELECT public.stock_existencia(A.id_emp, A.id_bodega, B.id_articulo) AS cant) EX ON true
                    WHERE A.id_trans = parm_trans;

                    insert into p_stock
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fecha_movimiento,
                    b.id_articulo,b.id_codbarra,a.id_bodega,a.id_estado,B.id_lote,B.id_ubicacion,
                    B.cantidad,c.signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_ajustestock A
                    inner join td_ajustestock B On a.id_trans=B.id_trans
                    inner join m_motivoajuste C on A.id_motivo=C.id
                    where A.id_trans=parm_trans;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_cargastock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    DELETE FROM p_stock WHERE id_trans = parm_trans;
                    DELETE FROM p_costos WHERE id_trans = parm_trans;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega, 0, A.documento, A.nro_docum, NULL, NULL,
                        A.id_proveedor, A.fecha_movimiento, B.id_articulo, B.cantidad, 1,
                        COALESCE(D.imp_costo_unitario, 0),
                        B.costo,
                        0,
                        EX.cant,
                        (B.cantidad + EX.cant),
                        CAST((B.costo * B.cantidad) AS numeric(20,2)),
                        CAST(B.costo AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_cargastock A
                    INNER JOIN td_cargastock B ON A.id_trans = B.id_trans
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega = D.id_bodega AND B.id_articulo = D.id_articulo
            -- Unidades = existencia fisica total (ver stock_existencia), no la cantidad del saldo de costos
            LEFT JOIN LATERAL (SELECT public.stock_existencia(A.id_emp, A.id_bodega, B.id_articulo) AS cant) EX ON true
                    WHERE A.id_trans = parm_trans;

                    INSERT INTO p_stock (
                        id_trans, id_emp, documento, nro_docum, documento_ref, nro_ref, fec_doc,
                        id_articulo, id_codbarra, id_bodega, id_estado, id_lote, id_ubicacion,
                        cantidad, signo, fec_venc, vista, linea, serie, fecha_mod, usuario_mod
                    )
                    SELECT A.id_trans, A.id_emp, A.documento, A.nro_docum, NULL, NULL, A.fecha_movimiento,
                        B.id_articulo, B.id_codbarra, A.id_bodega, A.id_estado, B.id_lote, B.id_ubicacion,
                        B.cantidad, 1, NULL, A.vista, B.linea, 'Imp', A.fecha_mod, p_usuario
                    FROM t_cargastock A
                    INNER JOIN td_cargastock B ON A.id_trans = B.id_trans
                    WHERE A.id_trans = parm_trans;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_trasladobodega(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    delete from p_stock where id_trans=parm_trans;
                    delete from p_costos where id_trans=parm_trans;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega_origen, 0, A.documento, A.nro_docum, NULL, NULL,
                        0, A.fecha_movimiento, B.id_articulo, B.cantidad, -1,
                        COALESCE(D.imp_costo_unitario, 0),
                        COALESCE(D.imp_costo_unitario, 0),
                        0,
                        EX.cant,
                        (EX.cant - B.cantidad),
                        CAST((B.cantidad * COALESCE(D.imp_costo_unitario, 0)) AS numeric(20,2)),
                        CAST(COALESCE(D.imp_costo_unitario, 0) AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_trasladobodega A
                    INNER JOIN td_trasladobodega B ON A.id_trans = B.id_trans
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega_origen = D.id_bodega AND B.id_articulo = D.id_articulo
                    -- Unidades = existencia fisica total (ver stock_existencia), no la cantidad del saldo de costos
                    LEFT JOIN LATERAL (SELECT public.stock_existencia(A.id_emp, A.id_bodega_origen, B.id_articulo) AS cant) EX ON true
                    WHERE A.id_trans = parm_trans
                      AND A.id_bodega_origen <> A.id_bodega_destino;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans,
                        B.linea + (SELECT COUNT(*) FROM td_trasladobodega WHERE id_trans = A.id_trans),
                        A.id_emp, A.id_bodega_destino, 0, A.documento, A.nro_docum, NULL, NULL,
                        0, A.fecha_movimiento, B.id_articulo, B.cantidad, 1,
                        COALESCE(ORIG.imp_costo_unitario, 0),
                        COALESCE(ORIG.imp_costo_unitario, 0),
                        0,
                        EXD.cant,
                        (EXD.cant + B.cantidad),
                        CAST((B.cantidad * COALESCE(ORIG.imp_costo_unitario, 0)) AS numeric(20,2)),
                        CAST(
                            ((EXD.cant * COALESCE(DEST.imp_costo_unitario,0)) + (B.cantidad * COALESCE(ORIG.imp_costo_unitario,0)))
                            / NULLIF((B.cantidad + EXD.cant), 0)
                        AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_trasladobodega A
                    INNER JOIN td_trasladobodega B ON A.id_trans = B.id_trans
                    LEFT JOIN s_costoxbodegas ORIG ON A.id_bodega_origen = ORIG.id_bodega AND B.id_articulo = ORIG.id_articulo
                    LEFT JOIN s_costoxbodegas DEST ON A.id_bodega_destino = DEST.id_bodega AND B.id_articulo = DEST.id_articulo
                    LEFT JOIN LATERAL (SELECT public.stock_existencia(A.id_emp, A.id_bodega_destino, B.id_articulo) AS cant) EXD ON true
                    WHERE A.id_trans = parm_trans
                      AND A.id_bodega_origen <> A.id_bodega_destino;

                    insert into p_stock (id_trans, id_emp, documento, nro_docum, documento_ref, nro_ref, fec_doc,
                        id_articulo, id_codbarra, id_bodega, id_estado, id_lote, id_ubicacion,
                        cantidad, signo, fec_venc, vista, linea, serie, fecha_mod, usuario_mod)
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fecha_movimiento,
                    b.id_articulo,b.id_codbarra,a.id_bodega_origen,a.id_estado_origen,B.id_lote,B.id_ubicacion,
                    B.cantidad,-1 signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_trasladobodega A
                    inner join td_trasladobodega B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans;

                    insert into p_stock (id_trans, id_emp, documento, nro_docum, documento_ref, nro_ref, fec_doc,
                        id_articulo, id_codbarra, id_bodega, id_estado, id_lote, id_ubicacion,
                        cantidad, signo, fec_venc, vista, linea, serie, fecha_mod, usuario_mod)
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fecha_movimiento,
                    b.id_articulo,b.id_codbarra,a.id_bodega_destino,a.id_estado_destino,B.id_lote,B.id_ubicacion,
                    B.cantidad,1 signo,null,A.vista,
                    B.linea + (SELECT COUNT(*) FROM td_trasladobodega WHERE id_trans = A.id_trans),
                    'Imp2',A.fecha_mod,p_usuario
                    from t_trasladobodega A
                    inner join td_trasladobodega B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_comercial_ventapos(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_compras_devoluciones(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    DELETE FROM p_stock WHERE id_trans = parm_trans;
                    DELETE FROM p_costos WHERE id_trans = parm_trans;

                    INSERT INTO p_costos(
                    id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                    id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                    stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, usuario_mod, fecha_mod)
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega, A.id_compra_origen, A.documento, A.nro_docum,
                           C.documento, C.nro_docum, A.id_proveedor, A.fec_doc,
                           B.id_articulo, B.cantidad, -1 signo,
                           COALESCE(D.imp_costo_unitario, 0) imp_costo_actual,
                           COALESCE(D.imp_costo_unitario, 0) imp_costo_nuevo,
                           0 imp_costo_adicional,
                           EX.cant stock_actual,
                           (EX.cant - B.cantidad) stock_nuevo,
                           cast((COALESCE(D.imp_costo_unitario, 0) * B.cantidad) as numeric(20,2)) imp_costo_total,
                           cast(COALESCE(D.imp_costo_unitario, 0) as numeric(20,0)) imp_costo_unitario,
                           A.vista, p_usuario, A.fecha_mod
                    FROM t_devolucioncompras A
                    INNER JOIN td_devolucioncompras B ON A.id_trans = B.id_trans
                    INNER JOIN t_compras C ON A.id_compra_origen = C.id_trans
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega = D.id_bodega AND B.id_articulo = D.id_articulo
                    -- Unidades = existencia fisica total (ver stock_existencia), no la fila de un solo estado y codigo de barra
                    LEFT JOIN LATERAL (SELECT public.stock_existencia(A.id_emp, A.id_bodega, B.id_articulo) AS cant) EX ON true
                    WHERE A.id_trans = parm_trans;

                    INSERT INTO p_stock
                    SELECT A.id_trans, A.id_emp, A.documento, A.nro_docum, C.documento, C.nro_docum, A.fec_doc,
                           B.id_articulo, B.id_codbarra, A.id_bodega, A.id_estado, B.id_lote, 0 id_ubicacion,
                           B.cantidad, -1 signo, null, A.vista, B.linea, 'Imp', A.fecha_mod, p_usuario
                    FROM t_devolucioncompras A
                    INNER JOIN td_devolucioncompras B ON A.id_trans = B.id_trans
                    INNER JOIN t_compras C ON A.id_compra_origen = C.id_trans
                    WHERE A.id_trans = parm_trans;

                END;
                $procedure$
    """,
]

# Downgrade: definiciones anteriores (capturadas de la base antes de M3)
SQL_DOWNGRADE = [
    r"""CREATE OR REPLACE PROCEDURE public.sp_compradirecta(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying, IN p_id_lista integer DEFAULT NULL::integer)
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
                    left join m_articulos ART on ART.id_articulo=B.id_articulo
                    left join m_impuesto IMP on IMP.id=ART.id_impuesto
                    where A.id_trans=parm_trans
                      and B.imp_precio_vta > 0
                      and p_id_lista is not null
                    order by B.linea;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_ajustestock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    INSERT INTO public.m_lotes(id, id_articulo, codigo_lote, fec_vencimiento)
                    SELECT id_lote, id_articulo, codigo_lote, fec_vencimiento
                    FROM public.td_ajustestocknuevolote WHERE id_trans=parm_trans;

                    delete from p_stock where id_trans=parm_trans;
                    delete from p_costos where id_trans=parm_trans;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega, 0, A.documento, A.nro_docum, NULL, NULL,
                        0, A.fecha_movimiento, B.id_articulo, B.cantidad, C.signo,
                        COALESCE(D.imp_costo_unitario, 0),
                        COALESCE(D.imp_costo_unitario, 0),
                        0,
                        COALESCE(D.cantidad, 0),
                        (COALESCE(D.cantidad, 0) + (B.cantidad * C.signo)),
                        CAST((B.cantidad * COALESCE(D.imp_costo_unitario, 0)) AS numeric(20,2)),
                        CAST(COALESCE(D.imp_costo_unitario, 0) AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_ajustestock A
                    INNER JOIN td_ajustestock B ON A.id_trans = B.id_trans
                    INNER JOIN m_motivoajuste C ON A.id_motivo = C.id
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega = D.id_bodega AND B.id_articulo = D.id_articulo
                    WHERE A.id_trans = parm_trans;

                    insert into p_stock
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fecha_movimiento,
                    b.id_articulo,b.id_codbarra,a.id_bodega,a.id_estado,B.id_lote,B.id_ubicacion,
                    B.cantidad,c.signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_ajustestock A
                    inner join td_ajustestock B On a.id_trans=B.id_trans
                    inner join m_motivoajuste C on A.id_motivo=C.id
                    where A.id_trans=parm_trans;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_cargastock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    DELETE FROM p_stock WHERE id_trans = parm_trans;
                    DELETE FROM p_costos WHERE id_trans = parm_trans;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega, 0, A.documento, A.nro_docum, NULL, NULL,
                        A.id_proveedor, A.fecha_movimiento, B.id_articulo, B.cantidad, 1,
                        COALESCE(D.imp_costo_unitario, 0),
                        B.costo,
                        0,
                        COALESCE(D.cantidad, 0),
                        (B.cantidad + COALESCE(D.cantidad, 0)),
                        CAST((B.costo * B.cantidad) AS numeric(20,2)),
                        CAST(B.costo AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_cargastock A
                    INNER JOIN td_cargastock B ON A.id_trans = B.id_trans
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega = D.id_bodega AND B.id_articulo = D.id_articulo
                    WHERE A.id_trans = parm_trans;

                    INSERT INTO p_stock (
                        id_trans, id_emp, documento, nro_docum, documento_ref, nro_ref, fec_doc,
                        id_articulo, id_codbarra, id_bodega, id_estado, id_lote, id_ubicacion,
                        cantidad, signo, fec_venc, vista, linea, serie, fecha_mod, usuario_mod
                    )
                    SELECT A.id_trans, A.id_emp, A.documento, A.nro_docum, NULL, NULL, A.fecha_movimiento,
                        B.id_articulo, B.id_codbarra, A.id_bodega, A.id_estado, B.id_lote, B.id_ubicacion,
                        B.cantidad, 1, NULL, A.vista, B.linea, 'Imp', A.fecha_mod, p_usuario
                    FROM t_cargastock A
                    INNER JOIN td_cargastock B ON A.id_trans = B.id_trans
                    WHERE A.id_trans = parm_trans;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_trasladobodega(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    delete from p_stock where id_trans=parm_trans;
                    delete from p_costos where id_trans=parm_trans;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega_origen, 0, A.documento, A.nro_docum, NULL, NULL,
                        0, A.fecha_movimiento, B.id_articulo, B.cantidad, -1,
                        COALESCE(D.imp_costo_unitario, 0),
                        COALESCE(D.imp_costo_unitario, 0),
                        0,
                        COALESCE(D.cantidad, 0),
                        (COALESCE(D.cantidad, 0) - B.cantidad),
                        CAST((B.cantidad * COALESCE(D.imp_costo_unitario, 0)) AS numeric(20,2)),
                        CAST(COALESCE(D.imp_costo_unitario, 0) AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_trasladobodega A
                    INNER JOIN td_trasladobodega B ON A.id_trans = B.id_trans
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega_origen = D.id_bodega AND B.id_articulo = D.id_articulo
                    WHERE A.id_trans = parm_trans
                      AND A.id_bodega_origen <> A.id_bodega_destino;

                    INSERT INTO p_costos (
                        id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                        id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                        stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
                    )
                    SELECT A.id_trans,
                        B.linea + (SELECT COUNT(*) FROM td_trasladobodega WHERE id_trans = A.id_trans),
                        A.id_emp, A.id_bodega_destino, 0, A.documento, A.nro_docum, NULL, NULL,
                        0, A.fecha_movimiento, B.id_articulo, B.cantidad, 1,
                        COALESCE(ORIG.imp_costo_unitario, 0),
                        COALESCE(ORIG.imp_costo_unitario, 0),
                        0,
                        COALESCE(DEST.cantidad, 0),
                        (COALESCE(DEST.cantidad, 0) + B.cantidad),
                        CAST((B.cantidad * COALESCE(ORIG.imp_costo_unitario, 0)) AS numeric(20,2)),
                        CAST(
                            ((COALESCE(DEST.cantidad,0) * COALESCE(DEST.imp_costo_unitario,0)) + (B.cantidad * COALESCE(ORIG.imp_costo_unitario,0)))
                            / NULLIF((B.cantidad + COALESCE(DEST.cantidad,0)), 0)
                        AS numeric(20,0)),
                        A.vista, A.fecha_mod
                    FROM t_trasladobodega A
                    INNER JOIN td_trasladobodega B ON A.id_trans = B.id_trans
                    LEFT JOIN s_costoxbodegas ORIG ON A.id_bodega_origen = ORIG.id_bodega AND B.id_articulo = ORIG.id_articulo
                    LEFT JOIN s_costoxbodegas DEST ON A.id_bodega_destino = DEST.id_bodega AND B.id_articulo = DEST.id_articulo
                    WHERE A.id_trans = parm_trans
                      AND A.id_bodega_origen <> A.id_bodega_destino;

                    insert into p_stock (id_trans, id_emp, documento, nro_docum, documento_ref, nro_ref, fec_doc,
                        id_articulo, id_codbarra, id_bodega, id_estado, id_lote, id_ubicacion,
                        cantidad, signo, fec_venc, vista, linea, serie, fecha_mod, usuario_mod)
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fecha_movimiento,
                    b.id_articulo,b.id_codbarra,a.id_bodega_origen,a.id_estado_origen,B.id_lote,B.id_ubicacion,
                    B.cantidad,-1 signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_trasladobodega A
                    inner join td_trasladobodega B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans;

                    insert into p_stock (id_trans, id_emp, documento, nro_docum, documento_ref, nro_ref, fec_doc,
                        id_articulo, id_codbarra, id_bodega, id_estado, id_lote, id_ubicacion,
                        cantidad, signo, fec_venc, vista, linea, serie, fecha_mod, usuario_mod)
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fecha_movimiento,
                    b.id_articulo,b.id_codbarra,a.id_bodega_destino,a.id_estado_destino,B.id_lote,B.id_ubicacion,
                    B.cantidad,1 signo,null,A.vista,
                    B.linea + (SELECT COUNT(*) FROM td_trasladobodega WHERE id_trans = A.id_trans),
                    'Imp2',A.fecha_mod,p_usuario
                    from t_trasladobodega A
                    inner join td_trasladobodega B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_comercial_ventapos(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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

                    insert into p_stock
                    select A.id_trans,A.id_emp,A.documento,a.nro_docum,null,null,A.fec_doc,
                    b.id_articulo,b.id_codbarra,a.id_bodega,a.id_estado,B.id_lote,0 id_ubicacion,
                    B.cantidad,-1 signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_facturas A
                    inner join td_facturas B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans;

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
                        COALESCE(D.cantidad,0) stock_actual,
                        (COALESCE(D.cantidad,0) - B.cantidad) stock_nuevo,
                        cast((COALESCE(D.imp_costo_unitario,0) * B.cantidad) as numeric(20,2)) imp_costo_total,
                        cast(COALESCE(D.imp_costo_unitario,0) as numeric(20,0)) imp_costo_unitario,
                        A.vista, p_usuario, A.fecha_mod
                    from t_facturas A
                    inner join td_facturas B on A.id_trans=B.id_trans
                    left join s_costoxbodegas D on A.id_bodega=D.id_bodega and B.id_articulo=D.id_articulo
                    where A.id_trans=parm_trans;

                END;
                $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_compras_devoluciones(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
                BEGIN
                    DELETE FROM p_stock WHERE id_trans = parm_trans;
                    DELETE FROM p_costos WHERE id_trans = parm_trans;

                    INSERT INTO p_costos(
                    id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
                    id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
                    stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, usuario_mod, fecha_mod)
                    SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega, A.id_compra_origen, A.documento, A.nro_docum,
                           C.documento, C.nro_docum, A.id_proveedor, A.fec_doc,
                           B.id_articulo, B.cantidad, -1 signo,
                           COALESCE(D.imp_costo_unitario, 0) imp_costo_actual,
                           COALESCE(D.imp_costo_unitario, 0) imp_costo_nuevo,
                           0 imp_costo_adicional,
                           COALESCE(E.cantidad, 0) stock_actual,
                           (COALESCE(E.cantidad, 0) - B.cantidad) stock_nuevo,
                           cast((COALESCE(D.imp_costo_unitario, 0) * B.cantidad) as numeric(20,2)) imp_costo_total,
                           cast(COALESCE(D.imp_costo_unitario, 0) as numeric(20,0)) imp_costo_unitario,
                           A.vista, p_usuario, A.fecha_mod
                    FROM t_devolucioncompras A
                    INNER JOIN td_devolucioncompras B ON A.id_trans = B.id_trans
                    INNER JOIN t_compras C ON A.id_compra_origen = C.id_trans
                    LEFT JOIN s_costoxbodegas D ON A.id_bodega = D.id_bodega AND B.id_articulo = D.id_articulo
                    LEFT JOIN s_stkbodegas E ON A.id_bodega = E.id_bodega AND B.id_articulo = E.id_articulo
                           AND A.id_estado = E.id_estado AND B.id_codbarra = E.id_codbarra
                    WHERE A.id_trans = parm_trans;

                    INSERT INTO p_stock
                    SELECT A.id_trans, A.id_emp, A.documento, A.nro_docum, C.documento, C.nro_docum, A.fec_doc,
                           B.id_articulo, B.id_codbarra, A.id_bodega, A.id_estado, B.id_lote, 0 id_ubicacion,
                           B.cantidad, -1 signo, null, A.vista, B.linea, 'Imp', A.fecha_mod, p_usuario
                    FROM t_devolucioncompras A
                    INNER JOIN td_devolucioncompras B ON A.id_trans = B.id_trans
                    INNER JOIN t_compras C ON A.id_compra_origen = C.id_trans
                    WHERE A.id_trans = parm_trans;

                END;
                $procedure$
    """,
    "DROP PROCEDURE public.sp_stock_reparar_cuadre_costos(integer)",
    "DROP FUNCTION public.stock_cuadre_costos(integer)",
]


def upgrade() -> None:
    for sql in SQL_UPGRADE:
        op.execute(sql)


def downgrade() -> None:
    for sql in SQL_DOWNGRADE:
        op.execute(sql)
