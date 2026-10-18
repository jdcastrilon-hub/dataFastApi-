"""Costo ponderado (imp_costo_unitario) redondeado a pesos enteros

Revision ID: 4b7e1c9a2f38
Revises: 7c3e9a2f1b56
Create Date: 2026-09-28 00:00:00.000000

El costo unitario que queda grabado en p_costos.imp_costo_unitario (el "costo
promedio ponderado" que alimenta todo el costeo hacia adelante: compras,
traslados, ventas, devoluciones, ajustes) ya se grababa con 2 decimales
(numeric(20,2)) en las formulas que hacen el blend real (compras y el destino
de traslado), pero el negocio opera en pesos colombianos, sin centavos -
se requiere que el valor final quede como PESO ENTERO, no con centavos.

No se altera el tipo de columna (sigue siendo numeric(20,2) en p_costos y
s_costoxbodegas, sin migracion de esquema ni riesgo sobre vistas/indices que
dependan de ese tipo) - solo se cambia, en cada SP que escribe
imp_costo_unitario, el redondeo de 2 decimales a 0 decimales. El resto de cada
procedimiento (imp_costo_total, imp_costo_actual, imp_costo_nuevo, jocs y
demas columnas) queda exactamente igual - esos reflejan el valor real de la
transaccion, no el promedio ponderado, y no forman parte de este ajuste.

Se toca TODO punto que escribe en p_costos.imp_costo_unitario (para que el
ledger no quede con unas filas en pesos enteros y otras con centavos), mas el
unico lugar fuera de p_costos que tambien recalcula el promedio ponderado:
sp_costeo_impacto_costeoxbodega, rama de reversion (borrar/editar una
transaccion), que actualiza s_costoxbodegas directamente - sin este ultimo,
borrar o editar cualquier compra/traslado reintroduciria centavos en el cache
de costo por bodega y el problema volveria a aparecer en la siguiente
transaccion que lo lea.

SPs/funciones tocados (CREATE OR REPLACE, misma firma - no requieren DROP):
- sp_compradirecta (formula de promedio ponderado real)
- sp_stock_impacto_trasladobodega (formula de promedio ponderado en destino;
  el origen solo transporta el costo existente, tambien se redondea por
  consistencia)
- sp_ajustecostos (costo nuevo digitado a mano)
- sp_stock_impacto_cargastock (costo inicial digitado a mano)
- sp_comercial_ventapos, sp_compras_devoluciones, sp_stock_impacto_ajustestock
  (solo transportan el costo ya vigente - se redondean por consistencia /
  defensa en profundidad, no porque calculen algo nuevo)
- sp_costeo_impacto_costeoxbodega (rama de reversion - unico punto que
  recalcula el promedio ponderado fuera de p_costos)
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '4b7e1c9a2f38'
down_revision = '7c3e9a2f1b56'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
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

                            INSERT INTO public.p_precios(
                            id_trans, linea, id_emp, id_lista, id_articulo,
                            precio_anterior, precio_nuevo, origen, usuario_mod, fecha_mod)
                            select A.id_trans, B.linea, A.id_emp, p_id_lista, B.id_articulo,
                            S.precio_venta, B.imp_precio_vta, 'COMPRA_DIRECTA', p_usuario, A.fecha_mod
                            from t_compras A
                            inner join td_compras B on A.id_trans=B.id_trans
                            left join s_precioxarticulo S on S.id_lista=p_id_lista and S.id_articulo=B.id_articulo
                            where A.id_trans=parm_trans
                              and B.imp_precio_vta > 0
                              and p_id_lista is not null
                            order by B.linea;

                        END;
                        $procedure$
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_trasladobodega(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_ajustecostos(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
         LANGUAGE plpgsql
        AS $procedure$

                        BEGIN
                            --Borramos Costos
                            delete from p_costos where id_trans=parm_trans;

                            --Insertamos costos
                            INSERT INTO public.p_costos(
                            id_trans, linea, id_emp,id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref, id_proveedor, fec_doc,
                            id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional, stock_actual, stock_nuevo,
                            imp_costo_total, imp_costo_unitario, vista, usuario_mod, fecha_mod)
                            select A.id_trans,1 linea,a.id_emp,A.id_bodega,0 id_trans_ref,A.documento,a.nro_docum,null,null,0 id_proveedor,A.fec_doc,
                            a.id_articulo,0 cantidad,1 signo,imp_costo_actual,imp_costo_nuevo,0 imp_costo_adicional,
                            COALESCE(B.cantidad, 0) stock_actual,
                            COALESCE(B.cantidad, 0) stock_nuevo,
                            cast((imp_costo_nuevo*COALESCE(B.cantidad, 0)) as numeric(20,2)) imp_costo_total,
                            cast(imp_costo_nuevo as numeric(20,0)) imp_costo_unitario,
                            A.vista, p_usuario, A.fecha_mod
                            from t_ajustecosto_articulo A
                            left join (select id_bodega,id_articulo,sum(cantidad) cantidad from s_stkbodegas
                                        group by id_bodega,id_articulo) B on A.id_bodega=B.id_bodega and A.id_articulo=B.id_articulo
                            where A.id_trans=parm_trans;


                        END;
                        $procedure$
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_cargastock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
    """)

    op.execute("""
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
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_compras_devoluciones(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_ajustestock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_costeo_impacto_costeoxbodega(IN operacion character varying, IN parm_trans integer, IN parm_linea integer)
         LANGUAGE plpgsql
        AS $procedure$
        BEGIN
            RAISE NOTICE 'linea: %', parm_linea;
            IF (operacion IN ('N')) THEN
                IF EXISTS (
                    SELECT 1
                    FROM p_costos A
                    INNER JOIN s_costoxbodegas B
                        ON  A.id_bodega = B.id_bodega
                        AND A.id_articulo = B.id_articulo
                    WHERE A.id_trans = parm_trans
                      AND A.linea = parm_linea
                ) THEN
                    UPDATE s_costoxbodegas SET
                        imp_costo_unitario=A.imp_costo_unitario,
                        cantidad = A.stock_nuevo
                    FROM p_costos A
                    WHERE A.id_bodega = s_costoxbodegas.id_bodega
                        AND A.id_articulo = s_costoxbodegas.id_articulo
                        AND A.id_trans = parm_trans
                        AND A.linea = parm_linea;
                ELSE
                    INSERT INTO s_costoxbodegas (id_bodega,id_articulo,cantidad,imp_costo_unitario, proceso)
                    SELECT
                        A.id_bodega,
                        A.id_articulo,
                        A.stock_nuevo,
                        A.imp_costo_unitario,
                        A.vista
                    FROM p_costos A
                    WHERE A.id_trans = parm_trans
                      AND A.linea = parm_linea;
                END IF;
            ELSE -- Operacion Borrar: revertir por valor (cantidad*costo), no por snapshot.
                 -- El termino que se resta/suma del pool de valor debe llevar el signo del
                 -- movimiento que se esta revirtiendo: un signo=+1 (ej. compra) le resta valor
                 -- al pool al revertirse; un signo=-1 (ej. devolucion) le SUMA valor de vuelta
                 -- al pool al revertirse (antes esto siempre restaba, sin importar el signo,
                 -- lo cual corrompia el costo promedio al revertir cualquier salida).
                UPDATE s_costoxbodegas SET
                    cantidad = s_costoxbodegas.cantidad - (A.cantidad * A.signo),
                    imp_costo_unitario = CASE
                        WHEN (s_costoxbodegas.cantidad - (A.cantidad * A.signo)) <= 0 THEN s_costoxbodegas.imp_costo_unitario
                        ELSE cast((((s_costoxbodegas.cantidad * s_costoxbodegas.imp_costo_unitario) - (A.imp_costo_total * A.signo)) / (s_costoxbodegas.cantidad - (A.cantidad * A.signo))) as numeric(20,0))
                    END
                FROM p_costos A
                WHERE A.id_bodega = s_costoxbodegas.id_bodega
                    AND A.id_articulo = s_costoxbodegas.id_articulo
                    AND A.id_trans = parm_trans
                    AND A.linea = parm_linea;
            END IF;
        END;
        $procedure$
    """)


def downgrade() -> None:
    op.execute("""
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
                            cast(((COALESCE(D.cantidad,0)*COALESCE(D.imp_costo_unitario,0))+(B.costo_unit*B.cantidad))/NULLIF((B.cantidad+COALESCE(D.cantidad,0)),0) as numeric(20,2)) imp_costo_unitario,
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

                            INSERT INTO public.p_precios(
                            id_trans, linea, id_emp, id_lista, id_articulo,
                            precio_anterior, precio_nuevo, origen, usuario_mod, fecha_mod)
                            select A.id_trans, B.linea, A.id_emp, p_id_lista, B.id_articulo,
                            S.precio_venta, B.imp_precio_vta, 'COMPRA_DIRECTA', p_usuario, A.fecha_mod
                            from t_compras A
                            inner join td_compras B on A.id_trans=B.id_trans
                            left join s_precioxarticulo S on S.id_lista=p_id_lista and S.id_articulo=B.id_articulo
                            where A.id_trans=parm_trans
                              and B.imp_precio_vta > 0
                              and p_id_lista is not null
                            order by B.linea;

                        END;
                        $procedure$
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_trasladobodega(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
                        CAST(COALESCE(D.imp_costo_unitario, 0) AS numeric(20,2)),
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
                        AS numeric(20,2)),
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
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_ajustecostos(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
         LANGUAGE plpgsql
        AS $procedure$

                        BEGIN
                            --Borramos Costos
                            delete from p_costos where id_trans=parm_trans;

                            --Insertamos costos
                            INSERT INTO public.p_costos(
                            id_trans, linea, id_emp,id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref, id_proveedor, fec_doc,
                            id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional, stock_actual, stock_nuevo,
                            imp_costo_total, imp_costo_unitario, vista, usuario_mod, fecha_mod)
                            select A.id_trans,1 linea,a.id_emp,A.id_bodega,0 id_trans_ref,A.documento,a.nro_docum,null,null,0 id_proveedor,A.fec_doc,
                            a.id_articulo,0 cantidad,1 signo,imp_costo_actual,imp_costo_nuevo,0 imp_costo_adicional,
                            COALESCE(B.cantidad, 0) stock_actual,
                            COALESCE(B.cantidad, 0) stock_nuevo,
                            cast((imp_costo_nuevo*COALESCE(B.cantidad, 0)) as numeric(20,2)) imp_costo_total,
                            imp_costo_nuevo imp_costo_unitario,
                            A.vista, p_usuario, A.fecha_mod
                            from t_ajustecosto_articulo A
                            left join (select id_bodega,id_articulo,sum(cantidad) cantidad from s_stkbodegas
                                        group by id_bodega,id_articulo) B on A.id_bodega=B.id_bodega and A.id_articulo=B.id_articulo
                            where A.id_trans=parm_trans;


                        END;
                        $procedure$
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_cargastock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
                        CAST(B.costo AS numeric(20,2)),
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
    """)

    op.execute("""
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
                        COALESCE(D.imp_costo_unitario,0) imp_costo_unitario,
                        A.vista, p_usuario, A.fecha_mod
                    from t_facturas A
                    inner join td_facturas B on A.id_trans=B.id_trans
                    left join s_costoxbodegas D on A.id_bodega=D.id_bodega and B.id_articulo=D.id_articulo
                    where A.id_trans=parm_trans;

                END;
                $procedure$
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_compras_devoluciones(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
                           COALESCE(D.imp_costo_unitario, 0) imp_costo_unitario,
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
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_ajustestock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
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
                        CAST(COALESCE(D.imp_costo_unitario, 0) AS numeric(20,2)),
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
    """)

    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_costeo_impacto_costeoxbodega(IN operacion character varying, IN parm_trans integer, IN parm_linea integer)
         LANGUAGE plpgsql
        AS $procedure$
        BEGIN
            RAISE NOTICE 'linea: %', parm_linea;
            IF (operacion IN ('N')) THEN
                IF EXISTS (
                    SELECT 1
                    FROM p_costos A
                    INNER JOIN s_costoxbodegas B
                        ON  A.id_bodega = B.id_bodega
                        AND A.id_articulo = B.id_articulo
                    WHERE A.id_trans = parm_trans
                      AND A.linea = parm_linea
                ) THEN
                    UPDATE s_costoxbodegas SET
                        imp_costo_unitario=A.imp_costo_unitario,
                        cantidad = A.stock_nuevo
                    FROM p_costos A
                    WHERE A.id_bodega = s_costoxbodegas.id_bodega
                        AND A.id_articulo = s_costoxbodegas.id_articulo
                        AND A.id_trans = parm_trans
                        AND A.linea = parm_linea;
                ELSE
                    INSERT INTO s_costoxbodegas (id_bodega,id_articulo,cantidad,imp_costo_unitario, proceso)
                    SELECT
                        A.id_bodega,
                        A.id_articulo,
                        A.stock_nuevo,
                        A.imp_costo_unitario,
                        A.vista
                    FROM p_costos A
                    WHERE A.id_trans = parm_trans
                      AND A.linea = parm_linea;
                END IF;
            ELSE -- Operacion Borrar: revertir por valor (cantidad*costo), no por snapshot.
                 -- El termino que se resta/suma del pool de valor debe llevar el signo del
                 -- movimiento que se esta revirtiendo: un signo=+1 (ej. compra) le resta valor
                 -- al pool al revertirse; un signo=-1 (ej. devolucion) le SUMA valor de vuelta
                 -- al pool al revertirse (antes esto siempre restaba, sin importar el signo,
                 -- lo cual corrompia el costo promedio al revertir cualquier salida).
                UPDATE s_costoxbodegas SET
                    cantidad = s_costoxbodegas.cantidad - (A.cantidad * A.signo),
                    imp_costo_unitario = CASE
                        WHEN (s_costoxbodegas.cantidad - (A.cantidad * A.signo)) <= 0 THEN s_costoxbodegas.imp_costo_unitario
                        ELSE cast((((s_costoxbodegas.cantidad * s_costoxbodegas.imp_costo_unitario) - (A.imp_costo_total * A.signo)) / (s_costoxbodegas.cantidad - (A.cantidad * A.signo))) as numeric(20,2))
                    END
                FROM p_costos A
                WHERE A.id_bodega = s_costoxbodegas.id_bodega
                    AND A.id_articulo = s_costoxbodegas.id_articulo
                    AND A.id_trans = parm_trans
                    AND A.linea = parm_linea;
            END IF;
        END;
        $procedure$
    """)
