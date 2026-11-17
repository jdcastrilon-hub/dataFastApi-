"""inventario fisico: cierre (aprobacion) y procedimiento de impacto en stock

Revision ID: e5b1c8d2a764
Revises: d3a7b9e1f452

Modulo Stock > Inventario Fisico > aprobacion.

  td_inventariofisico.cant_neteo   movimientos posteriores a la foto que se descontaron (congelado al aprobar)
  td_inventariofisico.cant_ajuste  diferencia final de la linea (reconteo o conteo menos teorica y neteo), con signo;
                                   es lo que el procedimiento escribe en p_stock. Congelado al aprobar: queda como
                                   auditoria de "foto + neteo + conteo = ajuste" en el mismo documento.
  t_inventariofisico.fecha_cierre / usuario_cierre   quien aprobo y cuando.

  sp_stock_impacto_inventariofisico   el inventario es el UNICO documento: escribe p_costos y p_stock directo desde
                                      td_inventariofisico (sin pasar por t_ajustestock). Mismo patron que
                                      sp_stock_impacto_ajustestock: el costo no cambia y p_costos va antes que p_stock.

Los campos id_motivo_sobrante / id_motivo_faltante / id_trans_ajuste_* de t_inventariofisico quedan sin uso con el
documento unico; se dejan (no se borra nada) por si se quieren usar para clasificar el movimiento en reportes.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'e5b1c8d2a764'
# Encadenada DESPUES de las migraciones de contabilidad (que tambien cuelgan de d3a7b9e1f452) para mantener un
# solo head. Es idempotente (IF NOT EXISTS / CREATE OR REPLACE): su SQL se ejecuto a mano el 2026-11-16, antes
# de que b2d0c7e19a55 estuviera aplicada, y al correr `upgrade head` queda como no-op.
down_revision: Union[str, Sequence[str], None] = 'b2d0c7e19a55'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.td_inventariofisico ADD COLUMN IF NOT EXISTS cant_neteo integer, ADD COLUMN IF NOT EXISTS cant_ajuste integer")
    op.execute("ALTER TABLE public.t_inventariofisico ADD COLUMN IF NOT EXISTS fecha_cierre timestamp, ADD COLUMN IF NOT EXISTS usuario_cierre varchar(50)")

    op.execute("""
CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_inventariofisico(
    IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL)
 LANGUAGE plpgsql
AS $procedure$
    -- Que hace. Aplica un Inventario Fisico aprobado (t_inventariofisico) a los ledgers. Reconstruye siempre lo de la
    --   transaccion (borra y reinserta p_costos y p_stock); los triggers de ambos actualizan los saldos s_*.
    -- Parametros. operacion se IGNORA (igual que en el ajuste); parm_trans = t_inventariofisico.id_trans, que es
    --   TAMBIEN el id_trans de sus movimientos; p_usuario = quien aprueba.
    -- Lee. t_inventariofisico, td_inventariofisico (solo lineas con cant_ajuste distinto de 0), s_costoxbodegas,
    --   stock_existencia().
    -- Escribe. p_costos, p_stock (y por trigger s_stkbodegas, s_stkestados, s_stkbodegaxlote, s_costoxbodegas).
    -- Reglas. cant_ajuste ya viene calculado y congelado por el repository (foto + neteo + conteo o reconteo): el
    --   signo del movimiento es el signo de cant_ajuste (sobrante entra, faltante sale). El costo NO cambia, se usa
    --   el costo vigente de la bodega. No valida nada: stock negativo y costo cero los controla
    --   sp_general_control_transacciones, que el repository llama despues.
    -- Lo llama. repository_conteo.aprobar_inventario.
    BEGIN
        DELETE FROM p_stock WHERE id_trans = parm_trans;
        DELETE FROM p_costos WHERE id_trans = parm_trans;

        INSERT INTO p_costos (
            id_trans, linea, id_emp, id_bodega, id_trans_ref, documento, nro_docum, documento_ref, nro_docum_ref,
            id_proveedor, fec_doc, id_articulo, cantidad, signo, imp_costo_actual, imp_costo_nuevo, imp_costo_adicional,
            stock_actual, stock_nuevo, imp_costo_total, imp_costo_unitario, vista, fecha_mod
        )
        SELECT A.id_trans, B.linea, A.id_emp, A.id_bodega, 0, A.documento, A.nro_docum, NULL, NULL,
            0, CURRENT_DATE, B.id_articulo, ABS(B.cant_ajuste), CAST(SIGN(B.cant_ajuste) AS integer),
            COALESCE(D.imp_costo_unitario, 0),
            COALESCE(D.imp_costo_unitario, 0),
            0,
            EX.cant,
            (EX.cant + B.cant_ajuste),
            CAST((ABS(B.cant_ajuste) * COALESCE(D.imp_costo_unitario, 0)) AS numeric(20,2)),
            CAST(COALESCE(D.imp_costo_unitario, 0) AS numeric(20,0)),
            A.vista, now()
        FROM t_inventariofisico A
        INNER JOIN td_inventariofisico B ON B.id_trans = A.id_trans
        LEFT JOIN s_costoxbodegas D ON A.id_bodega = D.id_bodega AND B.id_articulo = D.id_articulo
        LEFT JOIN LATERAL (SELECT public.stock_existencia(A.id_emp, A.id_bodega, B.id_articulo) AS cant) EX ON true
        WHERE A.id_trans = parm_trans AND COALESCE(B.cant_ajuste, 0) <> 0;

        INSERT INTO p_stock (
            id_trans, id_emp, documento, nro_docum, documento_ref, nro_ref, fec_doc, id_articulo, id_codbarra,
            id_bodega, id_estado, id_lote, id_ubicacion, cantidad, signo, fec_venc, vista, linea, serie,
            fecha_mod, usuario_mod
        )
        SELECT A.id_trans, A.id_emp, A.documento, A.nro_docum, NULL, NULL, CURRENT_DATE, B.id_articulo, B.id_codbarra,
            A.id_bodega, A.id_estado, B.id_lote, 0, ABS(B.cant_ajuste), CAST(SIGN(B.cant_ajuste) AS integer), NULL,
            A.vista, B.linea, 'Imp', now(), p_usuario
        FROM t_inventariofisico A
        INNER JOIN td_inventariofisico B ON B.id_trans = A.id_trans
        WHERE A.id_trans = parm_trans AND COALESCE(B.cant_ajuste, 0) <> 0;
    END;
$procedure$
    """)


def downgrade() -> None:
    op.execute("DROP PROCEDURE IF EXISTS public.sp_stock_impacto_inventariofisico(character varying, integer, character varying)")
    op.execute("ALTER TABLE public.t_inventariofisico DROP COLUMN fecha_cierre, DROP COLUMN usuario_cierre")
    op.execute("ALTER TABLE public.td_inventariofisico DROP COLUMN cant_neteo, DROP COLUMN cant_ajuste")
