"""alta de empresa: proveedor generico de la carga masiva de stock

Spec: docs/tecnica/specs/core/creacion-empresa.md

La carga masiva de stock exige un proveedor (t_cargastock.id_proveedor es obligatorio) y no hay uno real: usa el
proveedor generico "Inventario Inicial - Sin Proveedor" (codigo INVINICIAL). Hasta ahora se creaba al confirmar la primera
carga, con tipo de documento y ciudad fijos (1). sp_core_nuevaempresa lo siembra ahora con la empresa, con la ciudad de la
empresa y de forma idempotente; la carga lo sigue buscando por codigo (y lo crea si falta, p. ej. en empresas anteriores).

Las empresas ya existentes NO se tocan. downgrade: restaura el SP anterior; no borra proveedores.

Revision ID: f3b9d1a7c845
Revises: e8a3c5f1b296
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'f3b9d1a7c845'
down_revision: Union[str, Sequence[str], None] = 'e8a3c5f1b296'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SP_ANTES = """CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
 LANGUAGE plpgsql
AS $procedure$
        DECLARE
            v_logs json;
            v_id_sucursal integer;
            v_id_estado integer;
            v_id_motivo_pos integer;
            v_id_motivo_neg integer;
            v_id_categoria integer;
        BEGIN
            -- Logs de la empresa recien creada (misma transaccion) - se reusa tal
            -- cual en todos los maestros de abajo para no perder quien la creo.
            SELECT logs INTO v_logs FROM public.md_empresas WHERE id_emp = p_id_emp;

            -- Sucursal principal
            INSERT INTO public.m_sucursales (id_emp, cod_sucursal, nom_sucursal, id_ciudad, direccion, telefono, activo, logs, fecha_mod)
            SELECT id_emp, '01', 'Sucursal Principal', cod_ciudad, direccion, telefono, true, v_logs, now()
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Negocio principal
            INSERT INTO public.m_negocios (id_emp, cod_negocio, nom_negocio, logs, fecha_mod, activo)
            SELECT id_emp, '01', nom_emp, v_logs, now(), true
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Estados de stock por defecto
            INSERT INTO public.m_estados (id_emp, cod_estado, nom_estado, activo, obervacion, fecha_mod, logs)
            VALUES
                (p_id_emp, 'Disponible', 'Disponible en Bodega', true, 'Estado disponible para venta/consumo', now(), v_logs);

            -- Unidad de medida por defecto
            INSERT INTO public.m_unidades (id_emp, cod_unidad, nom_unidad, es_paquete, convuni, logs, fecha_mod)
            VALUES
                (p_id_emp, 'Und', 'Unidad', 'N', 0, v_logs, now());

            -- Motivos de ajuste de stock por defecto (positivo/negativo)
            INSERT INTO public.m_motivoajuste (id_emp, cod_motivo, nom_motivo, signo, activo, fecha_mod, logs)
            VALUES
                (p_id_emp, 'AjusteP+', 'Ajuste Positivo', 1, true, now(), v_logs),
                (p_id_emp, 'AjusteP-', 'Ajuste Negativo', -1, true, now(), v_logs);

            -- Tipos de servicio/costeo por defecto (id_costeo=2 es catalogo global, no por-empresa)
            -- maneja_inventario: el Servicio es un cobro sin existencias (no mueve p_stock ni p_costos).
            INSERT INTO public.m_tiposervicio (id_emp, cod_servicio, nom_servicio, id_costeo, maneja_inventario)
            VALUES
                (p_id_emp, 'Producto', 'Producto', 2, true),
                (p_id_emp, 'Servicio', 'Servicios', 2, false);


            -- Cliente por defecto "Consumidor final" (DIAN: CC 222222222222). Se crea siempre,
            -- aunque la facturacion electronica no este activa. Idempotente.
            INSERT INTO public.m_personas (id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, direccion, telefono, mail,
                                           id_ciudad, id_emp, tipo_persona, logs, fecha_mod)
            SELECT (SELECT id FROM public.m_tipodocumentos WHERE cod_tipodoc = 'CC'),
                   '222222222222', 'CONSUMIDOR', 'FINAL', 'CONSUMIDOR FINAL', '', '', '',
                   e.cod_ciudad, e.id_emp, 'N', e.logs, now()
            FROM public.md_empresas e
            WHERE e.id_emp = p_id_emp
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            INSERT INTO public.m_clientes (id_emp, id_persona, cod_tit, nom_cliente, activo, observacion, logs, fecha_mod)
            SELECT p.id_emp, p.id_persona, p.cod_tit, p.nombre_completo, true, 'Cliente por defecto (consumidor final)', p.logs, now()
            FROM public.m_personas p
            WHERE p.id_emp = p_id_emp AND p.cod_tit = '222222222222'
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            -- ============================================================================
            -- Datos iniciales para poder OPERAR desde el primer dia (todo idempotente:
            -- ON CONFLICT / NOT EXISTS, se puede volver a ejecutar sin duplicar).
            -- Lo que NO se siembra a proposito: documentos de venta y resolucion de numeracion,
            -- cajas, bancos, medios de pago distintos de efectivo, motivos de devolucion,
            -- prestamos y contabilidad (dependen de decisiones de cada cliente).
            -- ============================================================================
            SELECT id INTO v_id_sucursal FROM public.m_sucursales WHERE id_emp = p_id_emp AND cod_sucursal = '01';
            SELECT id INTO v_id_estado FROM public.m_estados WHERE id_emp = p_id_emp AND cod_estado = 'Disponible';
            SELECT id INTO v_id_motivo_pos FROM public.m_motivoajuste WHERE id_emp = p_id_emp AND cod_motivo = 'AjusteP+';
            SELECT id INTO v_id_motivo_neg FROM public.m_motivoajuste WHERE id_emp = p_id_emp AND cod_motivo = 'AjusteP-';

            -- Medio de pago Efectivo (codigo DIAN 10). El procedimiento de movimientos de caja lo busca
            -- por tipo = 'Efectivo'; sin esta fila no hay con que cobrar.
            INSERT INTO public.m_mediopagos (id_emp, tipo, orden, cod_dian, logs, fecha_mod)
            VALUES (p_id_emp, 'Efectivo', 1, '10', v_logs, now())
            ON CONFLICT (id_emp, tipo) DO NOTHING;

            -- Impuestos: IVA 19 %, IVA 5 %, IVA 0 % exento e IVA 0 % excluido (son dos cosas distintas
            -- para la DIAN). Los codigos siguen el formato del numerador (2 digitos) y el numerador
            -- queda en 4: el siguiente impuesto que cree el usuario sera 05.
            INSERT INTO public.m_impuesto (id_tipo, tasa_impu, nombre_tasa, es_exenta, porc_tasa, imp_minimo,
                                           fecha_mod, logs, id_emp, es_excluido)
            SELECT (SELECT id FROM public.m_tipoimpuesto WHERE tipoimpu = 'IVA' LIMIT 1),
                   v.tasa_impu, v.nombre, v.exenta, v.porc, 0, now(), v_logs, p_id_emp, v.excluido
            FROM (VALUES ('01', 'IVA 19%',         'N', 19::numeric, false),
                         ('02', 'IVA 5%',          'N',  5::numeric, false),
                         ('03', 'IVA 0% Exento',   'S',  0::numeric, false),
                         ('04', 'IVA 0% Excluido', 'N',  0::numeric, true)) AS v(tasa_impu, nombre, exenta, porc, excluido)
            ON CONFLICT (id_emp, tasa_impu) DO NOTHING;

            -- Bodega principal en la sucursal principal (codigo 01, formato del numerador de bodegas).
            INSERT INTO public.m_bodegas (id_sucursal, cod_bodega, nom_bodega, principal, tiene_ubicaciones,
                                          activo, logs, fecha_mod, id_emp)
            VALUES (v_id_sucursal, '01', 'Bodega Principal', 'SI', 'N', true, v_logs, now(), p_id_emp)
            ON CONFLICT (id_emp, cod_bodega) DO NOTHING;

            -- Categoria y subcategoria "General": sin ellas no se puede crear ningun articulo
            -- (id_categoria e id_subcategoria son obligatorios).
            INSERT INTO public.m_categorias (id_emp, cod_categoria, nom_categoria, logs, fecha_mod, estado)
            VALUES (p_id_emp, '01', 'General', v_logs, now(), true)
            ON CONFLICT (id_emp, cod_categoria) DO NOTHING;

            SELECT id INTO v_id_categoria FROM public.m_categorias WHERE id_emp = p_id_emp AND cod_categoria = '01';

            INSERT INTO public.m_subcategorias (categoria_id, cod_subcategoria, nom_subcategoria)
            VALUES (v_id_categoria, '01', 'General')
            ON CONFLICT (categoria_id, cod_subcategoria) DO NOTHING;

            -- Numeradores de los codigos que acabamos de sembrar: el siguiente que cree el usuario no
            -- debe repetir el 01 (la subcategoria tiene su propio numerador por categoria).
            INSERT INTO public.md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo, prefijo, longitud)
            VALUES (p_id_emp, 'IMPUESTO', 4, true, '', 6),
                   (p_id_emp, 'BODEGA', 1, true, '', 6),
                   (p_id_emp, 'CATEGORIA', 1, true, '', 6),
                   (p_id_emp, 'SUBCATEGORIA_' || v_id_categoria, 1, true, '', 6)
            ON CONFLICT (id_emp, codigo)
            DO UPDATE SET ultimo_valor = GREATEST(public.md_numeradores.ultimo_valor, EXCLUDED.ultimo_valor);

            -- Lista de precios general (la que usan ventas y compras para el precio de venta).
            INSERT INTO public.m_listaprecio (id_emp, nombre, es_general, activo, fecha_mod, logs)
            SELECT p_id_emp, 'General', true, true, now(), v_logs
            WHERE NOT EXISTS (SELECT 1 FROM public.m_listaprecio WHERE id_emp = p_id_emp AND es_general);

            -- Configuracion de Compras: estado de la mercancia recibida = Disponible. Sin esta fila,
            -- Compra Directa responde "Falta configurar el estado de mercancia por defecto".
            INSERT INTO public.m_confcompras (id_emp, id_estado_comp, act_precio_compra, logs, fecha_mod)
            VALUES (p_id_emp, v_id_estado, false, v_logs, now())
            ON CONFLICT (id_emp) DO NOTHING;

            -- Configuracion de Stock: estado por defecto y motivos del inventario fisico
            -- (sobrante = ajuste positivo, faltante = ajuste negativo).
            INSERT INTO public.m_confstock (id_emp, id_estado_default, inv_id_motivo_sobrante, inv_id_motivo_faltante,
                                            logs, fecha_mod)
            VALUES (p_id_emp, v_id_estado, v_id_motivo_pos, v_id_motivo_neg, v_logs, now())
            ON CONFLICT (id_emp) DO NOTHING;


            -- Tipos de disponibilidad por defecto (VENTAS, MOVIMIENTOS, REPOSICION):
            -- debe ir DESPUES de crear el estado 'Disponible' (es el que suma).
            CALL public.sp_stock_sembrar_disponibilidad(p_id_emp);
        END;
        $procedure$
"""

SP_NUEVO = """CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
 LANGUAGE plpgsql
AS $procedure$
        DECLARE
            v_logs json;
            v_id_sucursal integer;
            v_id_estado integer;
            v_id_motivo_pos integer;
            v_id_motivo_neg integer;
            v_id_categoria integer;
        BEGIN
            -- Logs de la empresa recien creada (misma transaccion) - se reusa tal
            -- cual en todos los maestros de abajo para no perder quien la creo.
            SELECT logs INTO v_logs FROM public.md_empresas WHERE id_emp = p_id_emp;

            -- Sucursal principal
            INSERT INTO public.m_sucursales (id_emp, cod_sucursal, nom_sucursal, id_ciudad, direccion, telefono, activo, logs, fecha_mod)
            SELECT id_emp, '01', 'Sucursal Principal', cod_ciudad, direccion, telefono, true, v_logs, now()
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Negocio principal
            INSERT INTO public.m_negocios (id_emp, cod_negocio, nom_negocio, logs, fecha_mod, activo)
            SELECT id_emp, '01', nom_emp, v_logs, now(), true
            FROM public.md_empresas
            WHERE id_emp = p_id_emp;

            -- Estados de stock por defecto
            INSERT INTO public.m_estados (id_emp, cod_estado, nom_estado, activo, obervacion, fecha_mod, logs)
            VALUES
                (p_id_emp, 'Disponible', 'Disponible en Bodega', true, 'Estado disponible para venta/consumo', now(), v_logs);

            -- Unidad de medida por defecto
            INSERT INTO public.m_unidades (id_emp, cod_unidad, nom_unidad, es_paquete, convuni, logs, fecha_mod)
            VALUES
                (p_id_emp, 'Und', 'Unidad', 'N', 0, v_logs, now());

            -- Motivos de ajuste de stock por defecto (positivo/negativo)
            INSERT INTO public.m_motivoajuste (id_emp, cod_motivo, nom_motivo, signo, activo, fecha_mod, logs)
            VALUES
                (p_id_emp, 'AjusteP+', 'Ajuste Positivo', 1, true, now(), v_logs),
                (p_id_emp, 'AjusteP-', 'Ajuste Negativo', -1, true, now(), v_logs);

            -- Tipos de servicio/costeo por defecto (id_costeo=2 es catalogo global, no por-empresa)
            -- maneja_inventario: el Servicio es un cobro sin existencias (no mueve p_stock ni p_costos).
            INSERT INTO public.m_tiposervicio (id_emp, cod_servicio, nom_servicio, id_costeo, maneja_inventario)
            VALUES
                (p_id_emp, 'Producto', 'Producto', 2, true),
                (p_id_emp, 'Servicio', 'Servicios', 2, false);


            -- Cliente por defecto "Consumidor final" (DIAN: CC 222222222222). Se crea siempre,
            -- aunque la facturacion electronica no este activa. Idempotente.
            INSERT INTO public.m_personas (id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, direccion, telefono, mail,
                                           id_ciudad, id_emp, tipo_persona, logs, fecha_mod)
            SELECT (SELECT id FROM public.m_tipodocumentos WHERE cod_tipodoc = 'CC'),
                   '222222222222', 'CONSUMIDOR', 'FINAL', 'CONSUMIDOR FINAL', '', '', '',
                   e.cod_ciudad, e.id_emp, 'N', e.logs, now()
            FROM public.md_empresas e
            WHERE e.id_emp = p_id_emp
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            INSERT INTO public.m_clientes (id_emp, id_persona, cod_tit, nom_cliente, activo, observacion, logs, fecha_mod)
            SELECT p.id_emp, p.id_persona, p.cod_tit, p.nombre_completo, true, 'Cliente por defecto (consumidor final)', p.logs, now()
            FROM public.m_personas p
            WHERE p.id_emp = p_id_emp AND p.cod_tit = '222222222222'
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            -- ============================================================================
            -- Datos iniciales para poder OPERAR desde el primer dia (todo idempotente:
            -- ON CONFLICT / NOT EXISTS, se puede volver a ejecutar sin duplicar).
            -- Lo que NO se siembra a proposito: documentos de venta y resolucion de numeracion,
            -- cajas, bancos, medios de pago distintos de efectivo, motivos de devolucion,
            -- prestamos y contabilidad (dependen de decisiones de cada cliente).
            -- ============================================================================
            SELECT id INTO v_id_sucursal FROM public.m_sucursales WHERE id_emp = p_id_emp AND cod_sucursal = '01';
            SELECT id INTO v_id_estado FROM public.m_estados WHERE id_emp = p_id_emp AND cod_estado = 'Disponible';
            SELECT id INTO v_id_motivo_pos FROM public.m_motivoajuste WHERE id_emp = p_id_emp AND cod_motivo = 'AjusteP+';
            SELECT id INTO v_id_motivo_neg FROM public.m_motivoajuste WHERE id_emp = p_id_emp AND cod_motivo = 'AjusteP-';

            -- Medio de pago Efectivo (codigo DIAN 10). El procedimiento de movimientos de caja lo busca
            -- por tipo = 'Efectivo'; sin esta fila no hay con que cobrar.
            INSERT INTO public.m_mediopagos (id_emp, tipo, orden, cod_dian, logs, fecha_mod)
            VALUES (p_id_emp, 'Efectivo', 1, '10', v_logs, now())
            ON CONFLICT (id_emp, tipo) DO NOTHING;

            -- Impuestos: IVA 19 %, IVA 5 %, IVA 0 % exento e IVA 0 % excluido (son dos cosas distintas
            -- para la DIAN). Los codigos siguen el formato del numerador (2 digitos) y el numerador
            -- queda en 4: el siguiente impuesto que cree el usuario sera 05.
            INSERT INTO public.m_impuesto (id_tipo, tasa_impu, nombre_tasa, es_exenta, porc_tasa, imp_minimo,
                                           fecha_mod, logs, id_emp, es_excluido)
            SELECT (SELECT id FROM public.m_tipoimpuesto WHERE tipoimpu = 'IVA' LIMIT 1),
                   v.tasa_impu, v.nombre, v.exenta, v.porc, 0, now(), v_logs, p_id_emp, v.excluido
            FROM (VALUES ('01', 'IVA 19%',         'N', 19::numeric, false),
                         ('02', 'IVA 5%',          'N',  5::numeric, false),
                         ('03', 'IVA 0% Exento',   'S',  0::numeric, false),
                         ('04', 'IVA 0% Excluido', 'N',  0::numeric, true)) AS v(tasa_impu, nombre, exenta, porc, excluido)
            ON CONFLICT (id_emp, tasa_impu) DO NOTHING;

            -- Bodega principal en la sucursal principal (codigo 01, formato del numerador de bodegas).
            INSERT INTO public.m_bodegas (id_sucursal, cod_bodega, nom_bodega, principal, tiene_ubicaciones,
                                          activo, logs, fecha_mod, id_emp)
            VALUES (v_id_sucursal, '01', 'Bodega Principal', 'SI', 'N', true, v_logs, now(), p_id_emp)
            ON CONFLICT (id_emp, cod_bodega) DO NOTHING;

            -- Categoria y subcategoria "General": sin ellas no se puede crear ningun articulo
            -- (id_categoria e id_subcategoria son obligatorios).
            INSERT INTO public.m_categorias (id_emp, cod_categoria, nom_categoria, logs, fecha_mod, estado)
            VALUES (p_id_emp, '01', 'General', v_logs, now(), true)
            ON CONFLICT (id_emp, cod_categoria) DO NOTHING;

            SELECT id INTO v_id_categoria FROM public.m_categorias WHERE id_emp = p_id_emp AND cod_categoria = '01';

            INSERT INTO public.m_subcategorias (categoria_id, cod_subcategoria, nom_subcategoria)
            VALUES (v_id_categoria, '01', 'General')
            ON CONFLICT (categoria_id, cod_subcategoria) DO NOTHING;

            -- Numeradores de los codigos que acabamos de sembrar: el siguiente que cree el usuario no
            -- debe repetir el 01 (la subcategoria tiene su propio numerador por categoria).
            INSERT INTO public.md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo, prefijo, longitud)
            VALUES (p_id_emp, 'IMPUESTO', 4, true, '', 6),
                   (p_id_emp, 'BODEGA', 1, true, '', 6),
                   (p_id_emp, 'CATEGORIA', 1, true, '', 6),
                   (p_id_emp, 'SUBCATEGORIA_' || v_id_categoria, 1, true, '', 6)
            ON CONFLICT (id_emp, codigo)
            DO UPDATE SET ultimo_valor = GREATEST(public.md_numeradores.ultimo_valor, EXCLUDED.ultimo_valor);

            -- Lista de precios general (la que usan ventas y compras para el precio de venta).
            INSERT INTO public.m_listaprecio (id_emp, nombre, es_general, activo, fecha_mod, logs)
            SELECT p_id_emp, 'General', true, true, now(), v_logs
            WHERE NOT EXISTS (SELECT 1 FROM public.m_listaprecio WHERE id_emp = p_id_emp AND es_general);

            -- Configuracion de Compras: estado de la mercancia recibida = Disponible. Sin esta fila,
            -- Compra Directa responde "Falta configurar el estado de mercancia por defecto".
            INSERT INTO public.m_confcompras (id_emp, id_estado_comp, act_precio_compra, logs, fecha_mod)
            VALUES (p_id_emp, v_id_estado, false, v_logs, now())
            ON CONFLICT (id_emp) DO NOTHING;

            -- Configuracion de Stock: estado por defecto y motivos del inventario fisico
            -- (sobrante = ajuste positivo, faltante = ajuste negativo).
            INSERT INTO public.m_confstock (id_emp, id_estado_default, inv_id_motivo_sobrante, inv_id_motivo_faltante,
                                            logs, fecha_mod)
            VALUES (p_id_emp, v_id_estado, v_id_motivo_pos, v_id_motivo_neg, v_logs, now())
            ON CONFLICT (id_emp) DO NOTHING;


            -- Proveedor generico de la carga masiva de stock ("Inventario Inicial - Sin Proveedor"). Toda carga
            -- masiva necesita un proveedor (t_cargastock.id_proveedor es obligatorio) y no hay uno real. Antes se
            -- creaba al confirmar la primera carga; ahora nace con la empresa (con la ciudad de la empresa, no una
            -- fija) y la carga lo reutiliza por el codigo INVINICIAL (ver repository_cargastock).
            INSERT INTO public.m_personas (id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, direccion, telefono, mail,
                                           id_ciudad, id_emp, tipo_persona, logs, fecha_mod)
            SELECT (SELECT id FROM public.m_tipodocumentos WHERE cod_tipodoc = 'CC'),
                   'INVINICIAL', 'Inventario Inicial', 'Sin Proveedor', 'Inventario Inicial - Sin Proveedor', '', '', '',
                   e.cod_ciudad, e.id_emp, 'N', e.logs, now()
            FROM public.md_empresas e
            WHERE e.id_emp = p_id_emp
            ON CONFLICT (id_emp, cod_tit) DO NOTHING;

            INSERT INTO public.m_proveedores (id_emp, id_persona, cod_tit, razon_social, regimen, activo, observacion, logs, fecha_mod)
            SELECT p.id_emp, p.id_persona, p.cod_tit, 'Inventario Inicial - Sin Proveedor', 'N/A', true,
                   'Proveedor generico usado por la carga masiva de inventario', p.logs, now()
            FROM public.m_personas p
            WHERE p.id_emp = p_id_emp AND p.cod_tit = 'INVINICIAL'
              AND NOT EXISTS (SELECT 1 FROM public.m_proveedores v WHERE v.id_emp = p_id_emp AND v.cod_tit = 'INVINICIAL');

            -- Tipos de disponibilidad por defecto (VENTAS, MOVIMIENTOS, REPOSICION):
            -- debe ir DESPUES de crear el estado 'Disponible' (es el que suma).
            CALL public.sp_stock_sembrar_disponibilidad(p_id_emp);
        END;
        $procedure$
"""


def upgrade() -> None:
    op.execute(SP_NUEVO)


def downgrade() -> None:
    op.execute(SP_ANTES)
