"""sp_compradirecta setear estado y registro_nuevo en codigos de barra nuevos

Revision ID: ada8fca84ac0
Revises: 5a8d1c4f9e23
Create Date: 2026-09-15 20:25:44.277123

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ada8fca84ac0'
down_revision: Union[str, Sequence[str], None] = '5a8d1c4f9e23'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    sp_compradirecta insertaba nuevos codigos de barra (staging
    td_comprasnewcodbarra, flujo "Referenciar Articulo") sin poblar
    estado/registro_nuevo - ninguna de las 2 columnas tiene DEFAULT en
    m_artxcodigobarra, asi que quedaban NULL. Eso rompe GET /bodega/articulos/search
    (schema_articulos.CodigoBarraBase exige ambos como bool obligatorio) al
    consultar despues el articulo referenciado (bug real detectado 2026-09-15,
    articulo 11997/id_codbarra 6045). estado=true (activo por defecto, mismo
    criterio que el Maestro de Articulos) / registro_nuevo=false (ya queda
    persistido de forma definitiva, mismo valor que usa
    sp_articulo_updatecodigosbarra para sus propios INSERT).
    """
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


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_compradirecta(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying, IN p_id_lista integer DEFAULT NULL::integer)
         LANGUAGE plpgsql
        AS $procedure$
                BEGIN
                    INSERT INTO public.m_artxcodigobarra(
                    id_articulo, id_codbarra, cod_barra, ref_barra)
                    select id_articulo, id_codbarra, cod_barra, ref_barra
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
