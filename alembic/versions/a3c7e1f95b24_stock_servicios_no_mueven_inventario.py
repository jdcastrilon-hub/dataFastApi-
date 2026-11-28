"""stock: los articulos de servicio no mueven inventario (funcion de apoyo, guarda en el control de stock, venta y nota credito)

Revision ID: a3c7e1f95b24
Revises: d2f6a9c3e517
Create Date: 2026-11-21 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md (pasos 2 y 3)

- stock_articulo_mueve_inventario(id_articulo): unica fuente de la regla (m_tiposervicio.maneja_inventario).
- sp_general_control_stock: rechaza (ERR_VAL) cualquier transaccion que haya escrito p_stock para un servicio.
  Cubre ajuste, traslado, compra, inventario fisico y venta, que pasan por sp_general_control_transacciones.
- sp_comercial_ventapos (venta directa y POS): las lineas de servicio NO escriben p_costos ni p_stock.
- sp_ventas_devoluciones (nota credito): la devolucion de un servicio NO escribe p_stock (el importe sigue
  yendo a saldo a favor por su propio camino).

Cada CREATE OR REPLACE parte del texto en vivo del procedimiento con una comprobacion previa de que el
fragmento a cambiar existe una sola vez (los SP se editan en vivo: si cambio, se aborta al generar).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'a3c7e1f95b24'
down_revision = 'd2f6a9c3e517'
branch_labels = None
depends_on = None


_FUNCION = """
CREATE OR REPLACE FUNCTION public.stock_articulo_mueve_inventario(p_id_articulo integer)
 RETURNS boolean
 LANGUAGE sql
 STABLE
AS $function$
    -- true si el tipo de producto del articulo mueve inventario (Producto, Insumo); false si es un servicio.
    -- Un articulo inexistente devuelve true: la regla solo excluye lo que SE SABE que es servicio.
    SELECT COALESCE(
        (SELECT t.maneja_inventario
           FROM public.m_articulos a
           JOIN public.m_tiposervicio t ON t.id = a.id_tiposervicio
          WHERE a.id_articulo = p_id_articulo),
        true)
$function$
"""

_CONTROL_STOCK_NUEVO = """
CREATE OR REPLACE PROCEDURE public.sp_general_control_stock(IN p_id_trans integer)
 LANGUAGE plpgsql
AS $procedure$
    -- Qué hace: rechaza la transacción si alguna combinación (bodega, estado, artículo, código de barra) que tocó p_stock
    --   quedó con saldo negativo en s_stkbodegas.
    -- Parámetros: p_id_trans = id de la transacción ya aplicada (sus líneas de p_stock ya están insertadas).
    -- Lee: p_stock, s_stkbodegas. Escribe: nada.
    -- Errores: RAISE EXCEPTION 'ERR_VAL: El artículo ID % no tiene stock suficiente en la bodega ID %. Saldo restante: %'
    --   (solo el primer caso encontrado). El repository lo convierte en TransaccionValidationError y hace rollback.
    -- Límites: solo mira s_stkbodegas; NO valida saldo negativo por lote (s_stkbodegaxlote).
    -- Lo llama: sp_general_control_transacciones, si la transacción tocó p_stock.
    -- Historial: 2026-10-24 se agregó este encabezado y se aclararon dos comentarios (solo comentarios, sin cambios de lógica).
DECLARE
    v_existe_negativo boolean;
    v_articulo_err integer;
    v_bodega_err integer;
    v_saldo_err integer;	
BEGIN
    -- Un articulo de servicio (m_tiposervicio.maneja_inventario = false) nunca mueve inventario: la venta y la
    -- nota credito ya saltan sus lineas; cualquier otro documento que lo intente se rechaza aqui.
    IF EXISTS (
        SELECT 1 FROM public.p_stock p
        WHERE p.id_trans = p_id_trans AND NOT public.stock_articulo_mueve_inventario(p.id_articulo)
    ) THEN
        RAISE EXCEPTION 'ERR_VAL: El articulo % es un servicio y no mueve inventario.',
            (SELECT a.cod_articulo FROM public.p_stock p JOIN public.m_articulos a ON a.id_articulo = p.id_articulo
             WHERE p.id_trans = p_id_trans AND NOT public.stock_articulo_mueve_inventario(p.id_articulo) LIMIT 1);
    END IF;

    -- Validamos si alguna bodega quedó en negativo para esta transacción
   SELECT EXISTS (
        SELECT 1 
        FROM public.s_stkbodegas s
        INNER JOIN public.p_stock p 
            ON s.id_bodega = p.id_bodega
			AND s.id_estado = p.id_estado
			AND s.id_articulo = p.id_articulo             
            AND s.id_codbarra = p.id_codbarra           
        WHERE p.id_trans = p_id_trans
          AND s.cantidad < 0
    ) INTO v_existe_negativo;

   IF v_existe_negativo THEN
        -- Se toma solo el primer caso con saldo negativo para armar el mensaje.
        SELECT s.id_articulo, s.id_bodega, s.cantidad 
        INTO v_articulo_err, v_bodega_err, v_saldo_err
        FROM public.s_stkbodegas s
        INNER JOIN public.p_stock p 
             ON s.id_bodega = p.id_bodega
			AND s.id_estado = p.id_estado
			AND s.id_articulo = p.id_articulo             
            AND s.id_codbarra = p.id_codbarra      
        WHERE p.id_trans = p_id_trans AND s.cantidad < 0
        LIMIT 1;

        RAISE EXCEPTION 'ERR_VAL: El artículo ID % no tiene stock suficiente en la bodega ID %. Saldo restante: %', 
            v_articulo_err, v_bodega_err, v_saldo_err;
    END IF;
    
    -- (Otros controles de stock se agregarían aquí.)
END;
$procedure$

"""
_VENTAPOS_NUEVO = """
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
                    where A.id_trans=parm_trans
                      and public.stock_articulo_mueve_inventario(B.id_articulo);

                    insert into p_stock
                    select A.id_trans,A.id_emp,A.documento,COALESCE(A.codigo_unico, A.nro_docum)::integer,null,null,A.fec_doc,
                    b.id_articulo,b.id_codbarra,a.id_bodega,a.id_estado,B.id_lote,0 id_ubicacion,
                    B.cantidad,-1 signo,null,A.vista,B.linea,'Imp',A.fecha_mod,p_usuario
                    from t_facturas A
                    inner join td_facturas B On a.id_trans=B.id_trans
                    where A.id_trans=parm_trans
                      and public.stock_articulo_mueve_inventario(B.id_articulo);

                END;
                $procedure$

"""
_DEVOLUCIONES_NUEVO = """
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
            WHERE A.id_trans = parm_trans
              AND public.stock_articulo_mueve_inventario(B.id_articulo);
        END;
        $procedure$

"""

_CONTROL_STOCK_ANTERIOR = """
CREATE OR REPLACE PROCEDURE public.sp_general_control_stock(IN p_id_trans integer)
 LANGUAGE plpgsql
AS $procedure$
    -- Qué hace: rechaza la transacción si alguna combinación (bodega, estado, artículo, código de barra) que tocó p_stock
    --   quedó con saldo negativo en s_stkbodegas.
    -- Parámetros: p_id_trans = id de la transacción ya aplicada (sus líneas de p_stock ya están insertadas).
    -- Lee: p_stock, s_stkbodegas. Escribe: nada.
    -- Errores: RAISE EXCEPTION 'ERR_VAL: El artículo ID % no tiene stock suficiente en la bodega ID %. Saldo restante: %'
    --   (solo el primer caso encontrado). El repository lo convierte en TransaccionValidationError y hace rollback.
    -- Límites: solo mira s_stkbodegas; NO valida saldo negativo por lote (s_stkbodegaxlote).
    -- Lo llama: sp_general_control_transacciones, si la transacción tocó p_stock.
    -- Historial: 2026-10-24 se agregó este encabezado y se aclararon dos comentarios (solo comentarios, sin cambios de lógica).
DECLARE
    v_existe_negativo boolean;
    v_articulo_err integer;
    v_bodega_err integer;
    v_saldo_err integer;	
BEGIN
    -- Validamos si alguna bodega quedó en negativo para esta transacción
   SELECT EXISTS (
        SELECT 1 
        FROM public.s_stkbodegas s
        INNER JOIN public.p_stock p 
            ON s.id_bodega = p.id_bodega
			AND s.id_estado = p.id_estado
			AND s.id_articulo = p.id_articulo             
            AND s.id_codbarra = p.id_codbarra           
        WHERE p.id_trans = p_id_trans
          AND s.cantidad < 0
    ) INTO v_existe_negativo;

   IF v_existe_negativo THEN
        -- Se toma solo el primer caso con saldo negativo para armar el mensaje.
        SELECT s.id_articulo, s.id_bodega, s.cantidad 
        INTO v_articulo_err, v_bodega_err, v_saldo_err
        FROM public.s_stkbodegas s
        INNER JOIN public.p_stock p 
             ON s.id_bodega = p.id_bodega
			AND s.id_estado = p.id_estado
			AND s.id_articulo = p.id_articulo             
            AND s.id_codbarra = p.id_codbarra      
        WHERE p.id_trans = p_id_trans AND s.cantidad < 0
        LIMIT 1;

        RAISE EXCEPTION 'ERR_VAL: El artículo ID % no tiene stock suficiente en la bodega ID %. Saldo restante: %', 
            v_articulo_err, v_bodega_err, v_saldo_err;
    END IF;
    
    -- (Otros controles de stock se agregarían aquí.)
END;
$procedure$

"""
_VENTAPOS_ANTERIOR = """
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
_DEVOLUCIONES_ANTERIOR = """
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


def upgrade() -> None:
    op.execute(_FUNCION)
    op.execute(_CONTROL_STOCK_NUEVO)
    op.execute(_VENTAPOS_NUEVO)
    op.execute(_DEVOLUCIONES_NUEVO)


def downgrade() -> None:
    op.execute(_DEVOLUCIONES_ANTERIOR)
    op.execute(_VENTAPOS_ANTERIOR)
    op.execute(_CONTROL_STOCK_ANTERIOR)
    op.execute("DROP FUNCTION public.stock_articulo_mueve_inventario(integer)")
