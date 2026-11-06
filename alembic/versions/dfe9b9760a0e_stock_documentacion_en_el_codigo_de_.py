"""stock documentacion en el codigo de ajuste de stock y bodegas

Revision ID: dfe9b9760a0e
Revises: 0469e4c0c3ab
Create Date: 2026-10-24

Documentacion: docs V2, Documentacion/_Estandar/Arquitectura/Documentacion de SP y funciones

SOLO COMENTARIOS. No cambia ninguna logica, columna ni dato:

  - Agrega un encabezado (que hace, parametros, que lee y escribe, reglas, quien lo llama, historial) al
    principio del cuerpo de 15 procedimientos, funciones y funciones de trigger que usan Ajuste de Stock y
    Bodegas, y reescribe 2 comentarios tentativos de sp_general_control_stock.
  - Agrega COMMENT ON a esos 15 objetos y a sp_general_control_transacciones y sp_general_control_costo
    (que ya estaban bien comentados y no se reemplazan).
  - Agrega COMMENT ON de tabla y de columna a m_bodegas, t_ajustestock, td_ajustestock y
    td_ajustestocknuevolote.

Salvaguarda: las rutinas se editan en vivo. Antes de reemplazar nada se compara el cuerpo SIN comentarios
de cada objeto contra el esperado (sha256 de ESPERADOS); si alguien lo cambio despues de generar esta
migracion, se aborta sin tocar nada y hay que regenerarla. Asi no se pisa un cambio ajeno.

Downgrade: quita los COMMENT ON y NO restaura los cuerpos (los encabezados son comentarios inofensivos y
reponer el texto anterior podria pisar cambios posteriores).
"""
import hashlib
import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'dfe9b9760a0e'
down_revision: Union[str, Sequence[str], None] = '0469e4c0c3ab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# firma -> sha256 del cuerpo normalizado (sin comentarios de linea completa ni espacios) que se espera encontrar en la BD
ESPERADOS = {
    "sp_stock_impacto_ajustestock(character varying,integer,character varying)": "ee73c34eecef92f52013d89a27df9bd9158e44ab8accf23ee4e5d4e69d5e4472",
    "sp_general_control_stock(integer)": "729f4dbee37141f2beb99ed847aa773b7930ba5ec6d31cc1dbde68a0cb4fdc0a",
    "stock_existencia(integer,integer,integer)": "cf78b976c29d83851cf99c77bdb5aaab3a410a9e021e330753c048b6c7c0a08d",
    "p_stock_insert()": "2465fe0962b1088a550de648f29fd3bcf794d63f1ee4bd1209ab0f64298e4086",
    "p_stock_delete()": "4e8601faba5b97cac6e8ef467a0628e80803de6a9359ae47b4ea1ca3ad988665",
    "sp_stock_impacto_stkbodegas(character varying,integer,integer)": "a63583a9b01197a9871dfab8e32973d51a9a7878c8e3e53f3297f5b9a4c30686",
    "sp_stock_impacto_stkestados(character varying,integer,integer)": "d25fda68d2f2c0599f3788e1f7e3a188238432b0c7024795491ba520363ab86f",
    "sp_stock_impacto_stkbodegaxlote(character varying,integer,integer)": "c24ccbf63eb79f6e87b61b705f2431035329892413be39a01f1dc84d57cd6af2",
    "p_costos_insert()": "b59718a672785a1d8781f5e07821a9dd2e03d5174ec58516003f1056fcf2c7c7",
    "p_costos_delete()": "62f9fbf29819bc3e4c74d36927c452e392c21492eb5ca142c4cb839eee6156b5",
    "p_costos_variacion_insert()": "2a6bb46342b6e8a5788fe9047b8ad439a7cb29d3eaac3d1d9d9af2238ea66d7a",
    "p_costos_variacion_delete()": "3aa58b0fc5a008d528dd2e25864fae0d75ee6dcab1be61047f6796d5eb43ef31",
    "sp_costeo_impacto_costeoxbodega(character varying,integer,integer)": "e9d64c555cf0b63022e9a01e709ea236c7a4b68bc45d52774385749f76039530",
    "stockdisponiblexbodega(integer,integer,integer,integer)": "ab124f986730f04b96d28a924ae93fac9d6aaf5dc72367ea3bafa5d84853cf19",
    "articulo_obtener_stock_masivo_bodega(integer,integer,text)": "ce340b1f16afb430d00da09574f4112576c5bb4bc267bd56b57fc8144be0fa98"
}


def _normalizar(definicion):
    lineas = [l for l in definicion.replace("\r", "").splitlines() if l.strip() and not re.match(r"^\s*--", l)]
    return re.sub(r"\s+", " ", " ".join(lineas)).strip()


def _verificar_definiciones():
    conn = op.get_bind()
    for firma, esperado in ESPERADOS.items():
        vivo = conn.execute(sa.text("SELECT pg_get_functiondef(to_regprocedure(:f))"), {"f": firma}).scalar()
        if vivo is None:
            raise RuntimeError("No existe " + firma + ": regenerar esta migracion.")
        if hashlib.sha256(_normalizar(vivo).encode("utf-8")).hexdigest() != esperado:
            raise RuntimeError(
                firma + " cambio en la base despues de generar esta migracion (el cuerpo sin comentarios ya no coincide). "
                "No se aplico nada. Releer la definicion viva y regenerar la migracion para no pisar ese cambio."
            )


SQL_UPGRADE = [
r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_ajustestock(IN operacion character varying, IN parm_trans integer, IN p_usuario character varying DEFAULT NULL::character varying)
 LANGUAGE plpgsql
AS $procedure$
    -- Qué hace: aplica un Ajuste de Stock (t_ajustestock) a los ledgers. Siempre reconstruye lo de la transacción
    --   (borra y reinserta p_costos y p_stock), por eso sirve igual para alta y para edición.
    --   1) crea en m_lotes los lotes nuevos que el ajuste dejó en td_ajustestocknuevolote;
    --   2) reinserta p_costos y 3) reinserta p_stock; los triggers de ambos actualizan los saldos s_*.
    -- Parámetros: operacion se IGNORA ('N' alta y 'E' edición hacen lo mismo); parm_trans = t_ajustestock.id_trans;
    --   p_usuario = quien guarda (va a p_stock.usuario_mod; el repository lo toma de logs[-1].usuario_mod).
    -- Lee: t_ajustestock, td_ajustestock, td_ajustestocknuevolote, m_motivoajuste, s_costoxbodegas, stock_existencia().
    -- Escribe: m_lotes, p_costos, p_stock (y por trigger s_stkbodegas, s_stkestados, s_stkbodegaxlote, s_costoxbodegas).
    -- Reglas: el signo sale del motivo (m_motivoajuste.signo) y es el mismo para p_costos y p_stock. El costo NO cambia:
    --   imp_costo_actual = imp_costo_nuevo = costo vigente de la bodega (0 si no hay fila). stock_actual es la existencia
    --   física total ANTES del movimiento (stock_existencia), por eso p_costos se inserta antes que p_stock.
    --   No valida nada: stock negativo y costo cero los controla sp_general_control_transacciones, que el repository llama después.
    -- Precondición: td_ajustestocknuevolote solo debe traer lotes aún no creados (el INSERT en m_lotes no tiene ON CONFLICT);
    --   el repository reemplaza esas filas en cada edición.
    -- Lo llama: repository_ajusteStock (create_ajustestock y update_ajustestock).
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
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
                $procedure$""",
r"""CREATE OR REPLACE PROCEDURE public.sp_general_control_stock(IN p_id_trans integer)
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
$procedure$""",
r"""CREATE OR REPLACE FUNCTION public.stock_existencia(p_id_emp integer, p_id_bodega integer, p_id_articulo integer)
 RETURNS integer
 LANGUAGE sql
 STABLE
AS $function$
    -- Qué hace: existencia física total de un artículo: suma s_stkbodegas de TODOS los estados y códigos de barra.
    -- Parámetros: p_id_bodega = 0 suma todas las bodegas de la empresa; distinto de 0, solo esa bodega.
    -- No distingue disponibilidad: el stock en un estado no vendible cuenta igual (para la disponibilidad por tipo
    --   ver stock_disponibilidad y stock_disponibilidad_articulo).
    -- Lee: s_stkbodegas. Devuelve 0 si no hay filas.
    -- Lo llaman, entre otros, los SP que escriben p_costos para calcular stock_actual y stock_nuevo: sp_stock_impacto_ajustestock,
    --   sp_stock_impacto_cargastock, sp_stock_impacto_trasladobodega, sp_compradirecta, sp_comercial_ventapos, sp_compras_devoluciones.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
    SELECT COALESCE(SUM(s.cantidad), 0)::integer
    FROM public.s_stkbodegas s
    WHERE s.id_emp = p_id_emp
      AND s.id_articulo = p_id_articulo
      AND (p_id_bodega = 0 OR s.id_bodega = p_id_bodega);
$function$""",
r"""CREATE OR REPLACE FUNCTION public.p_stock_insert()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: función del trigger ins_p_stock (AFTER INSERT, por fila de p_stock). Suma la línea recién insertada
    --   a los tres saldos llamando a sp_stock_impacto_stkestados, sp_stock_impacto_stkbodegas y sp_stock_impacto_stkbodegaxlote
    --   con operacion 'N' (alta).
    -- Escribe (vía SP): s_stkestados, s_stkbodegas, s_stkbodegaxlote. La aplicación nunca escribe esos saldos directamente.
    -- Contraparte: p_stock_delete.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
BEGIN
    CALL public.sp_stock_impacto_stkestados('N', NEW.id_trans, NEW.linea);
    CALL public.sp_stock_impacto_stkbodegas('N', NEW.id_trans, NEW.linea);
    CALL public.sp_stock_impacto_stkbodegaxlote('N', NEW.id_trans, NEW.linea);
    RETURN NEW;
END;
$function$""",
r"""CREATE OR REPLACE FUNCTION public.p_stock_delete()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: función del trigger del_p_stock (BEFORE DELETE, por fila de p_stock). Resta la línea que se va a borrar
    --   de los tres saldos (operacion 'B', baja) antes de que desaparezca. Es lo que revierte el stock al eliminar un documento.
    -- Escribe (vía SP): s_stkestados, s_stkbodegas, s_stkbodegaxlote.
    -- Contraparte: p_stock_insert.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
BEGIN
    CALL public.sp_stock_impacto_stkestados('B', OLD.id_trans, OLD.linea);
    CALL public.sp_stock_impacto_stkbodegas('B', OLD.id_trans, OLD.linea);
    CALL public.sp_stock_impacto_stkbodegaxlote('B', OLD.id_trans, OLD.linea);
   RETURN OLD;
END;
$function$""",
r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_stkbodegas(IN operacion character varying, IN parm_trans integer, IN parm_linea integer)
 LANGUAGE plpgsql
AS $procedure$
    -- Qué hace: aplica UNA línea de p_stock al saldo s_stkbodegas, cuya clave es (bodega, estado, artículo, código de barra).
    -- Parámetros: operacion 'N' = alta: suma cantidad*signo a la fila (si no existe la crea con proceso = p_stock.vista);
    --   cualquier otro valor (el trigger de borrado manda 'B') = baja: resta cantidad*signo.
    --   parm_trans y parm_linea = clave de la línea en p_stock.
    -- Lee: p_stock. Escribe: s_stkbodegas.
    -- Nota: aplica el delta de la línea, no recalcula desde p_stock; y usa IF EXISTS + INSERT/UPDATE en vez de un upsert
    --   atómico (la concurrencia entre dos movimientos de una combinación nueva no está analizada).
    -- Lo llama: p_stock_insert y p_stock_delete (triggers).
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
BEGIN
    IF (operacion IN ('N')) THEN
        IF EXISTS (
            SELECT 1
            FROM p_stock A
            INNER JOIN s_stkbodegas B
                ON  A.id_bodega = B.id_bodega
                AND A.id_estado = B.id_estado
                AND A.id_articulo = B.id_articulo
                AND A.id_codbarra=B.id_codbarra
            WHERE A.id_trans = parm_trans
              AND A.linea = parm_linea
        ) THEN
            UPDATE s_stkbodegas SET
                cantidad = s_stkbodegas.cantidad + (A.cantidad * A.signo)
            FROM p_stock A
            WHERE A.id_bodega = s_stkbodegas.id_bodega
                AND A.id_estado = s_stkbodegas.id_estado
                AND A.id_articulo = s_stkbodegas.id_articulo
                AND A.id_codbarra=s_stkbodegas.id_codbarra
                AND A.id_trans = parm_trans
                AND A.linea = parm_linea;
        ELSE
            INSERT INTO s_stkbodegas (id_bodega,id_estado, id_articulo,id_codbarra, cantidad, proceso, id_emp)
            SELECT
                A.id_bodega,
                A.id_estado,
                A.id_articulo,
                A.id_codbarra,
                (A.cantidad * A.signo),
                A.vista,
                A.id_emp
            FROM p_stock A
            WHERE A.id_trans = parm_trans
              AND A.linea = parm_linea;
        END IF;
    ELSE
        UPDATE s_stkbodegas SET
            cantidad = s_stkbodegas.cantidad - (A.cantidad * A.signo)
        FROM p_stock A
        WHERE A.id_bodega=s_stkbodegas.id_bodega
            AND A.id_estado = s_stkbodegas.id_estado
            AND A.id_articulo = s_stkbodegas.id_articulo
            AND A.id_codbarra=s_stkbodegas.id_codbarra
            AND A.id_trans = parm_trans
            AND A.linea = parm_linea;
    END IF;
END;
$procedure$""",
r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_stkestados(IN operacion character varying, IN parm_trans integer, IN parm_linea integer)
 LANGUAGE plpgsql
AS $procedure$
    -- Qué hace: aplica UNA línea de p_stock al saldo s_stkestados, cuya clave es (estado, artículo, código de barra),
    --   es decir SIN bodega: total del estado en todas las bodegas.
    -- Parámetros: operacion 'N' = alta: suma cantidad*signo (si la fila no existe la crea con proceso = p_stock.vista);
    --   cualquier otro valor (el trigger de borrado manda 'B') = baja: resta. parm_trans y parm_linea = clave de la línea en p_stock.
    -- Lee: p_stock. Escribe: s_stkestados.
    -- Nota: aplica el delta de la línea, no recalcula; y no es un upsert atómico (ver sp_stock_impacto_stkbodegas).
    -- Lo llama: p_stock_insert y p_stock_delete (triggers).
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
BEGIN
    IF (operacion IN ('N')) THEN
        IF EXISTS (
            SELECT 1
            FROM p_stock A
            JOIN s_stkestados B
                ON  A.id_estado = B.id_estado
                AND A.id_articulo = B.id_articulo
                AND A.id_codbarra=B.id_codbarra
            WHERE A.id_trans = parm_trans
              AND A.linea = parm_linea
        ) THEN
            UPDATE s_stkestados SET
                cantidad = s_stkestados.cantidad + (A.cantidad * A.signo)
            FROM p_stock A
            WHERE A.id_estado = s_stkestados.id_estado
                AND A.id_articulo = s_stkestados.id_articulo
                AND A.id_codbarra=s_stkestados.id_codbarra
                AND A.id_trans = parm_trans
                AND A.linea = parm_linea;
        ELSE
            INSERT INTO s_stkestados (id_estado, id_articulo,id_codbarra, cantidad, proceso, id_emp)
            SELECT
                A.id_estado,
                A.id_articulo,
                A.id_codbarra,
                (A.cantidad * A.signo),
                A.vista,
                A.id_emp
            FROM p_stock A
            WHERE A.id_trans = parm_trans
              AND A.linea = parm_linea;
        END IF;
    ELSE
        UPDATE s_stkestados SET
            cantidad = s_stkestados.cantidad - (A.cantidad * A.signo)
        FROM p_stock A
        WHERE A.id_estado = s_stkestados.id_estado
            AND A.id_articulo = s_stkestados.id_articulo
            AND A.id_codbarra=s_stkestados.id_codbarra
            AND A.id_trans = parm_trans
            AND A.linea = parm_linea;
    END IF;
END;
$procedure$""",
r"""CREATE OR REPLACE PROCEDURE public.sp_stock_impacto_stkbodegaxlote(IN operacion character varying, IN parm_trans integer, IN parm_linea integer)
 LANGUAGE plpgsql
AS $procedure$
    -- Qué hace: aplica UNA línea de p_stock al saldo s_stkbodegaxlote, cuya clave es (bodega, estado, artículo, código de barra, lote).
    -- Parámetros: operacion 'N' = alta: suma cantidad*signo (si la fila no existe la crea con proceso = p_stock.vista);
    --   cualquier otro valor (el trigger de borrado manda 'B') = baja: resta. parm_trans y parm_linea = clave de la línea en p_stock.
    -- Lee: p_stock. Escribe: s_stkbodegaxlote. Un movimiento sin lote usa id_lote = 0 (también genera fila).
    -- Nota: aplica el delta de la línea, no recalcula; y no es un upsert atómico (ver sp_stock_impacto_stkbodegas).
    -- Lo llama: p_stock_insert y p_stock_delete (triggers).
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
BEGIN
    IF (operacion IN ('N')) THEN
        IF EXISTS (
            SELECT 1
            FROM p_stock A
            INNER JOIN s_stkbodegaxlote B
                ON  A.id_bodega = B.id_bodega
                AND A.id_estado = B.id_estado
                AND A.id_articulo = B.id_articulo
                AND A.id_codbarra = B.id_codbarra
                AND A.id_lote = B.id_lote
            WHERE A.id_trans = parm_trans
              AND A.linea = parm_linea
        ) THEN
            UPDATE s_stkbodegaxlote SET
                cantidad = s_stkbodegaxlote.cantidad + (A.cantidad * A.signo)
            FROM p_stock A
            WHERE A.id_bodega = s_stkbodegaxlote.id_bodega
                AND A.id_estado = s_stkbodegaxlote.id_estado
                AND A.id_articulo = s_stkbodegaxlote.id_articulo
                AND A.id_codbarra = s_stkbodegaxlote.id_codbarra
                AND A.id_lote = s_stkbodegaxlote.id_lote
                AND A.id_trans = parm_trans
                AND A.linea = parm_linea;
        ELSE
            INSERT INTO s_stkbodegaxlote (id_bodega, id_estado, id_articulo, id_codbarra, id_lote, cantidad, proceso, id_emp)
            SELECT
                A.id_bodega,
                A.id_estado,
                A.id_articulo,
                A.id_codbarra,
                A.id_lote,
                (A.cantidad * A.signo),
                A.vista,
                A.id_emp
            FROM p_stock A
            WHERE A.id_trans = parm_trans
              AND A.linea = parm_linea;
        END IF;
    ELSE
        UPDATE s_stkbodegaxlote SET
            cantidad = s_stkbodegaxlote.cantidad - (A.cantidad * A.signo)
        FROM p_stock A
        WHERE A.id_bodega = s_stkbodegaxlote.id_bodega
            AND A.id_estado = s_stkbodegaxlote.id_estado
            AND A.id_articulo = s_stkbodegaxlote.id_articulo
            AND A.id_codbarra = s_stkbodegaxlote.id_codbarra
            AND A.id_lote = s_stkbodegaxlote.id_lote
            AND A.id_trans = parm_trans
            AND A.linea = parm_linea;
    END IF;
END;
$procedure$""",
r"""CREATE OR REPLACE FUNCTION public.p_costos_insert()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: función del trigger ins_p_costos (AFTER INSERT, por fila de p_costos). Aplica la línea al saldo de costo
    --   s_costoxbodegas llamando a sp_costeo_impacto_costeoxbodega con operacion 'N' (alta).
    -- Escribe (vía SP): s_costoxbodegas. Contraparte: p_costos_delete.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).

BEGIN

	-- Impacto costo x bodega
	CALL public.sp_costeo_impacto_costeoxbodega( 'N',
        NEW.id_trans,
        NEW.linea);

    RETURN NEW;
END;
$function$""",
r"""CREATE OR REPLACE FUNCTION public.p_costos_delete()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: función del trigger del_p_costos (BEFORE DELETE, por fila de p_costos). Revierte en s_costoxbodegas la línea
    --   que se va a borrar, con operacion 'B' (baja).
    -- Escribe (vía SP): s_costoxbodegas. Contraparte: p_costos_insert.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
BEGIN
    CALL public.sp_costeo_impacto_costeoxbodega('B', OLD.id_trans, OLD.linea);
    RETURN OLD;
END;
$function$""",
r"""CREATE OR REPLACE FUNCTION public.p_costos_variacion_insert()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: función del trigger ins_p_costos_variacion (AFTER INSERT, por fila de p_costos). Registra en el historial
    --   s_costovariacion solo los cambios REALES de costo: cuando el costo promedio resultante (imp_costo_unitario) es distinto
    --   del costo vigente antes del movimiento (imp_costo_actual). Si no cambió, no escribe nada.
    -- Columnas: stock_anterior = stock_actual, costo_anterior = imp_costo_actual, costo_movimiento = imp_costo_nuevo,
    --   costo_nuevo_promedio = imp_costo_unitario. Es un upsert por (id_trans, linea).
    -- Escribe: s_costovariacion. Contraparte: p_costos_variacion_delete.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
        BEGIN
            IF NEW.imp_costo_unitario IS DISTINCT FROM NEW.imp_costo_actual THEN
                INSERT INTO public.s_costovariacion (
                    id_trans, linea, id_emp, id_bodega, id_articulo, id_proveedor, fec_doc,
                    documento, nro_docum, vista, cantidad, stock_anterior, costo_anterior,
                    costo_movimiento, costo_nuevo_promedio, usuario_mod, fecha_mod)
                VALUES (
                    NEW.id_trans, NEW.linea, NEW.id_emp, NEW.id_bodega, NEW.id_articulo,
                    NULLIF(NEW.id_proveedor, 0), NEW.fec_doc, NEW.documento, NEW.nro_docum,
                    NEW.vista, NEW.cantidad, NEW.stock_actual, NEW.imp_costo_actual,
                    NEW.imp_costo_nuevo, NEW.imp_costo_unitario, NEW.usuario_mod, NEW.fecha_mod)
                ON CONFLICT (id_trans, linea) DO UPDATE SET
                    id_emp = EXCLUDED.id_emp, id_bodega = EXCLUDED.id_bodega,
                    id_articulo = EXCLUDED.id_articulo, id_proveedor = EXCLUDED.id_proveedor,
                    fec_doc = EXCLUDED.fec_doc, documento = EXCLUDED.documento,
                    nro_docum = EXCLUDED.nro_docum, vista = EXCLUDED.vista,
                    cantidad = EXCLUDED.cantidad, stock_anterior = EXCLUDED.stock_anterior,
                    costo_anterior = EXCLUDED.costo_anterior,
                    costo_movimiento = EXCLUDED.costo_movimiento,
                    costo_nuevo_promedio = EXCLUDED.costo_nuevo_promedio,
                    usuario_mod = EXCLUDED.usuario_mod, fecha_mod = EXCLUDED.fecha_mod;
            END IF;
            RETURN NEW;
        END;
        $function$""",
r"""CREATE OR REPLACE FUNCTION public.p_costos_variacion_delete()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: función del trigger del_p_costos_variacion (BEFORE DELETE, por fila de p_costos). Borra de s_costovariacion
    --   la fila de la línea que se elimina, por (id_trans, linea).
    -- Escribe: s_costovariacion. Contraparte: p_costos_variacion_insert.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
        BEGIN
            DELETE FROM public.s_costovariacion WHERE id_trans = OLD.id_trans AND linea = OLD.linea;
            RETURN OLD;
        END;
        $function$""",
r"""CREATE OR REPLACE PROCEDURE public.sp_costeo_impacto_costeoxbodega(IN operacion character varying, IN parm_trans integer, IN parm_linea integer)
 LANGUAGE plpgsql
AS $procedure$
    -- Qué hace: aplica UNA línea de p_costos al saldo de costo s_costoxbodegas, cuya clave es (bodega, artículo).
    -- Parámetros: operacion 'N' = alta: deja en el saldo el costo promedio calculado por el movimiento (imp_costo_unitario) y las
    --   unidades resultantes (stock_nuevo); si la fila no existe la crea. Cualquier otro valor (el trigger de borrado manda 'B') = baja:
    --   resta cantidad*signo y recalcula el costo por VALOR (ver el comentario de abajo). parm_trans y parm_linea = clave en p_costos.
    -- Lee: p_costos. Escribe: s_costoxbodegas.
    -- Ojo: en el alta SUSTITUYE la cantidad por stock_nuevo (no suma), por eso stock_nuevo tiene que calcularlo bien cada SP de origen.
    -- Nota: el RAISE NOTICE de abajo es de depuración y se emite en cada inserción de p_costos.
    -- Lo llama: p_costos_insert y p_costos_delete (triggers).
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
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
        $procedure$""",
r"""CREATE OR REPLACE FUNCTION public.stockdisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer)
 RETURNS TABLE(stock integer)
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: saldo (existencia) de un artículo y código de barra en una bodega y un estado; 0 si no hay fila.
    --   Devuelve una fila con la columna stock.
    -- Límites: NO considera el lote (para un artículo con lote es el total del artículo) ni los tipos de disponibilidad
    --   (para eso ver stock_disponibilidad y stock_disponibilidad_articulo).
    -- Lee: s_stkbodegas.
    -- Lo llama: GET /bodega/bodegas/stockDisponiblexBodega (repository_bodega.get_stock_disponible), usado por Ajuste y Traslado.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).

DECLARE 
	v_stock integer;
BEGIN

	select cantidad from s_stkbodegas INTO v_stock
	where id_bodega=param_bodega_id
	and id_estado=param_estado_id
	and id_articulo=param_articulo_id
	and id_codbarra=param_id_codbarra;

	RETURN QUERY
	SELECT 
		COALESCE(v_stock, 0);
END
$function$""",
r"""CREATE OR REPLACE FUNCTION public.articulo_obtener_stock_masivo_bodega(p_id_bodega integer, p_id_estado integer, p_cadena_codigos text)
 RETURNS TABLE(idcodbarra integer, stock integer)
 LANGUAGE plpgsql
AS $function$
    -- Qué hace: lo mismo que stockdisponiblexbodega para varios códigos de barra a la vez, contra una bodega y un estado.
    -- Parámetros: p_cadena_codigos = ids de código de barra (m_artxcodigobarra.id_codbarra) separados por guion, ej. '12-15-20'.
    --   Devuelve (idcodbarra, stock); stock = 0 si no hay saldo o si el id no existe.
    -- Lee: m_artxcodigobarra, s_stkbodegas. Requiere PostgreSQL 14 o superior (string_to_table). No considera lote.
    -- Lo llama: GET /bodega/bodegas/stockDisponibleMasivo; se usa al cambiar de bodega o estado con la grilla ya cargada.
    -- Historial: 2026-10-24 se agregó este encabezado (solo comentarios, sin cambios de lógica).
    BEGIN
        RETURN QUERY

        WITH items_separados AS (
            SELECT string_to_table(p_cadena_codigos, '-')::INTEGER AS codigo
        )
        SELECT
            a.codigo,
            COALESCE(s.cantidad, 0)::INTEGER AS stock
        FROM items_separados a
        LEFT JOIN m_artxcodigobarra cb ON cb.id_codbarra = a.codigo
        LEFT JOIN s_stkbodegas s
            ON s.id_codbarra = a.codigo
            AND s.id_articulo = cb.id_articulo
            AND s.id_bodega = p_id_bodega
            AND s.id_estado = p_id_estado;
    END;
    $function$""",
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_ajustestock(character varying,integer,character varying) IS 'Aplica un Ajuste de Stock a los ledgers: crea los lotes nuevos y reconstruye p_costos y p_stock de la transacción. El parámetro operacion se ignora.'""",
r"""COMMENT ON PROCEDURE public.sp_general_control_transacciones(integer) IS 'Punto único de control de una transacción ya aplicada: rechaza (ERR_VAL) stock negativo, artículos sin costo o estado no vendible, según los ledgers que tocó.'""",
r"""COMMENT ON PROCEDURE public.sp_general_control_stock(integer) IS 'Rechaza la transacción (ERR_VAL) si alguna bodega, estado, artículo y código de barra que tocó p_stock quedó con saldo negativo en s_stkbodegas.'""",
r"""COMMENT ON PROCEDURE public.sp_general_control_costo(integer) IS 'Rechaza la transacción (ERR_VAL) si algún artículo movido tiene costo unitario cero en p_costos, para no dejar inventario a costo cero.'""",
r"""COMMENT ON FUNCTION public.stock_existencia(integer,integer,integer) IS 'Existencia física total de un artículo (todos los estados y códigos de barra) en una bodega; con id_bodega = 0 suma todas las bodegas de la empresa.'""",
r"""COMMENT ON FUNCTION public.p_stock_insert() IS 'Trigger ins_p_stock (AFTER INSERT por fila): suma la línea nueva de p_stock a s_stkestados, s_stkbodegas y s_stkbodegaxlote.'""",
r"""COMMENT ON FUNCTION public.p_stock_delete() IS 'Trigger del_p_stock (BEFORE DELETE por fila): resta de los tres saldos s_stk* la línea que se borra de p_stock; es lo que revierte el stock al eliminar un documento.'""",
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_stkbodegas(character varying,integer,integer) IS 'Aplica una línea de p_stock al saldo s_stkbodegas (bodega, estado, artículo, código de barra): ''N'' suma cantidad*signo, cualquier otro valor resta.'""",
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_stkestados(character varying,integer,integer) IS 'Aplica una línea de p_stock al saldo s_stkestados (estado, artículo, código de barra; sin bodega): ''N'' suma cantidad*signo, cualquier otro valor resta.'""",
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_stkbodegaxlote(character varying,integer,integer) IS 'Aplica una línea de p_stock al saldo s_stkbodegaxlote (bodega, estado, artículo, código de barra, lote): ''N'' suma cantidad*signo, cualquier otro valor resta.'""",
r"""COMMENT ON FUNCTION public.p_costos_insert() IS 'Trigger ins_p_costos (AFTER INSERT por fila): aplica la línea de p_costos al saldo de costo s_costoxbodegas.'""",
r"""COMMENT ON FUNCTION public.p_costos_delete() IS 'Trigger del_p_costos (BEFORE DELETE por fila): revierte en s_costoxbodegas la línea de p_costos que se borra.'""",
r"""COMMENT ON FUNCTION public.p_costos_variacion_insert() IS 'Trigger ins_p_costos_variacion (AFTER INSERT por fila): registra en s_costovariacion los cambios reales de costo promedio (costo nuevo distinto del vigente).'""",
r"""COMMENT ON FUNCTION public.p_costos_variacion_delete() IS 'Trigger del_p_costos_variacion (BEFORE DELETE por fila): borra de s_costovariacion la fila de la línea de p_costos que se elimina.'""",
r"""COMMENT ON PROCEDURE public.sp_costeo_impacto_costeoxbodega(character varying,integer,integer) IS 'Aplica una línea de p_costos al saldo de costo s_costoxbodegas (bodega, artículo): ''N'' fija costo y unidades resultantes; cualquier otro valor revierte por valor.'""",
r"""COMMENT ON FUNCTION public.stockdisponiblexbodega(integer,integer,integer,integer) IS 'Saldo de un artículo y código de barra en una bodega y estado (0 si no hay fila). No considera el lote.'""",
r"""COMMENT ON FUNCTION public.articulo_obtener_stock_masivo_bodega(integer,integer,text) IS 'Saldo de varios códigos de barra (ids separados por guion) en una bodega y estado, en una sola consulta.'""",
r"""COMMENT ON TABLE public.m_bodegas IS 'Bodegas: lugares donde se guarda inventario. Cada una pertenece a una sucursal y a una empresa. Pantalla Inventario > Catalogos > Bodegas.'""",
r"""COMMENT ON COLUMN public.m_bodegas.id IS 'Identificador autonumérico.'""",
r"""COMMENT ON COLUMN public.m_bodegas.id_emp IS 'Empresa dueña de la bodega (FK md_empresas). Al guardar sale del JWT, no del cuerpo de la petición.'""",
r"""COMMENT ON COLUMN public.m_bodegas.id_sucursal IS 'Sucursal a la que pertenece la bodega (FK m_sucursales).'""",
r"""COMMENT ON COLUMN public.m_bodegas.cod_bodega IS 'Código de dos dígitos asignado por el numerador BODEGA de la empresa (01, 02...). Único por empresa; pueden quedar saltos.'""",
r"""COMMENT ON COLUMN public.m_bodegas.nom_bodega IS 'Nombre de la bodega (máx. 80 caracteres).'""",
r"""COMMENT ON COLUMN public.m_bodegas.principal IS 'SI o NO: marca la bodega por defecto (aparece primero en las listas de selección). No hay restricción de una sola principal.'""",
r"""COMMENT ON COLUMN public.m_bodegas.tiene_ubicaciones IS 'S o N: si la bodega maneja ubicaciones internas. La pantalla siempre guarda N.'""",
r"""COMMENT ON COLUMN public.m_bodegas.activo IS 'Si es false la bodega no se ofrece en los demás formularios; se conserva su historia.'""",
r"""COMMENT ON COLUMN public.m_bodegas.logs IS 'Auditoría en JSON: lista de {operacion, usuario_mod, fecha_mod}; se conservan las últimas 10 entradas.'""",
r"""COMMENT ON COLUMN public.m_bodegas.fecha_mod IS 'Fecha y hora de la última modificación.'""",
r"""COMMENT ON TABLE public.t_ajustestock IS 'Cabecera del Ajuste de Stock, el documento que corrige el saldo de una bodega. El detalle está en td_ajustestock y el efecto en p_stock y p_costos con la misma id_trans.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_trans IS 'Identificador de la transacción; es la misma llave que usan p_stock y p_costos para este documento.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_emp IS 'Empresa dueña del documento; al guardar sale del JWT.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_bodega IS 'Bodega cuyo saldo se corrige. Sin FK: la integridad la dan las FK de p_stock.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.documento IS 'Tipo de documento; hoy siempre ''ajuste''.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.nro_docum IS 'Número de documento asignado por el numerador AJUSTESTOCK de la empresa dueña de la bodega; pueden quedar saltos.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_calculo IS 'Siempre 1 (lo fija el formulario); ningún código lo lee. Significado original por confirmar.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.fecha_movimiento IS 'Fecha contable del ajuste.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_estado IS 'Estado del stock que se corrige (m_estados).'""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_motivo IS 'Motivo del ajuste (m_motivoajuste): su signo decide si el ajuste suma (+1) o resta (-1).'""",
r"""COMMENT ON COLUMN public.t_ajustestock.observacion IS 'Explicación libre del ajuste. Es obligatoria solo en la pantalla.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.vista IS 'Proceso de origen (''AjusteStock''); se copia a p_stock.vista y a la columna proceso de los saldos.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.fecha_mod IS 'Fecha y hora de la última modificación.'""",
r"""COMMENT ON COLUMN public.t_ajustestock.logs IS 'Auditoría en JSON: lista de {operacion, usuario_mod, fecha_mod}; se conservan las últimas 10 entradas.'""",
r"""COMMENT ON TABLE public.td_ajustestock IS 'Detalle del Ajuste de Stock: una línea por artículo y código de barra. La cantidad es siempre positiva; el signo lo da el motivo de la cabecera.'""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_trans IS 'Cabecera a la que pertenece (t_ajustestock.id_trans).'""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_articulo IS 'Artículo ajustado (m_articulos).'""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_codbarra IS 'Código de barra o presentación del artículo (m_artxcodigobarra.id_codbarra).'""",
r"""COMMENT ON COLUMN public.td_ajustestock.linea IS 'Número de línea; el servidor lo reasigna 1, 2, 3... al guardar.'""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_ubicacion IS 'Ubicación dentro de la bodega; 0 = sin ubicación (lo que guarda hoy el formulario).'""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_lote IS 'Lote del artículo (m_lotes); 0 = sin lote.'""",
r"""COMMENT ON COLUMN public.td_ajustestock.cant_disp IS 'Disponible que mostraba la pantalla al ajustar. Informativo: el impacto no lo usa.'""",
r"""COMMENT ON COLUMN public.td_ajustestock.cantidad IS 'Unidades a ajustar (positivas); suman o restan según el signo del motivo.'""",
r"""COMMENT ON TABLE public.td_ajustestocknuevolote IS 'Staging de los lotes nuevos de un Ajuste de Stock: se reservan al editar y solo se crean en m_lotes cuando se guarda el ajuste.'""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.id_trans IS 'Cabecera a la que pertenece (FK t_ajustestock).'""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.id_articulo IS 'Artículo al que pertenece el lote.'""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.id_lote IS 'Identificador del lote, reservado con nextval de la secuencia de m_lotes (se convierte en m_lotes.id).'""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.linea IS 'Número de línea dentro del staging.'""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.codigo_lote IS 'Código del lote que escribió el usuario.'""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.fec_vencimiento IS 'Fecha de vencimiento del lote (obligatoria en m_lotes).'""",
]

SQL_DOWNGRADE = [
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_ajustestock(character varying,integer,character varying) IS NULL""",
r"""COMMENT ON PROCEDURE public.sp_general_control_transacciones(integer) IS NULL""",
r"""COMMENT ON PROCEDURE public.sp_general_control_stock(integer) IS NULL""",
r"""COMMENT ON PROCEDURE public.sp_general_control_costo(integer) IS NULL""",
r"""COMMENT ON FUNCTION public.stock_existencia(integer,integer,integer) IS NULL""",
r"""COMMENT ON FUNCTION public.p_stock_insert() IS NULL""",
r"""COMMENT ON FUNCTION public.p_stock_delete() IS NULL""",
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_stkbodegas(character varying,integer,integer) IS NULL""",
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_stkestados(character varying,integer,integer) IS NULL""",
r"""COMMENT ON PROCEDURE public.sp_stock_impacto_stkbodegaxlote(character varying,integer,integer) IS NULL""",
r"""COMMENT ON FUNCTION public.p_costos_insert() IS NULL""",
r"""COMMENT ON FUNCTION public.p_costos_delete() IS NULL""",
r"""COMMENT ON FUNCTION public.p_costos_variacion_insert() IS NULL""",
r"""COMMENT ON FUNCTION public.p_costos_variacion_delete() IS NULL""",
r"""COMMENT ON PROCEDURE public.sp_costeo_impacto_costeoxbodega(character varying,integer,integer) IS NULL""",
r"""COMMENT ON FUNCTION public.stockdisponiblexbodega(integer,integer,integer,integer) IS NULL""",
r"""COMMENT ON FUNCTION public.articulo_obtener_stock_masivo_bodega(integer,integer,text) IS NULL""",
r"""COMMENT ON TABLE public.m_bodegas IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.id IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.id_emp IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.id_sucursal IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.cod_bodega IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.nom_bodega IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.principal IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.tiene_ubicaciones IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.activo IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.logs IS NULL""",
r"""COMMENT ON COLUMN public.m_bodegas.fecha_mod IS NULL""",
r"""COMMENT ON TABLE public.t_ajustestock IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_trans IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_emp IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_bodega IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.documento IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.nro_docum IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_calculo IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.fecha_movimiento IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_estado IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.id_motivo IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.observacion IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.vista IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.fecha_mod IS NULL""",
r"""COMMENT ON COLUMN public.t_ajustestock.logs IS NULL""",
r"""COMMENT ON TABLE public.td_ajustestock IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_trans IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_articulo IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_codbarra IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.linea IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_ubicacion IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.id_lote IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.cant_disp IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestock.cantidad IS NULL""",
r"""COMMENT ON TABLE public.td_ajustestocknuevolote IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.id_trans IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.id_articulo IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.id_lote IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.linea IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.codigo_lote IS NULL""",
r"""COMMENT ON COLUMN public.td_ajustestocknuevolote.fec_vencimiento IS NULL""",

]


def upgrade() -> None:
    _verificar_definiciones()
    for sql in SQL_UPGRADE:
        op.execute(sql)


def downgrade() -> None:
    for sql in SQL_DOWNGRADE:
        op.execute(sql)
