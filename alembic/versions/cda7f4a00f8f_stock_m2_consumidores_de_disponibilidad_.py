"""stock M2 consumidores de disponibilidad y existencia

Revision ID: cda7f4a00f8f
Revises: 98dc2c8617a9
Create Date: 2026-10-21 19:01:35.305923

Spec: docs/tecnica/specs/stock/disponibilidad-y-valoracion-por-estado.md (fase M2)
Requiere M1 (139b1003621e) y el renombre de funciones (98dc2c8617a9).

- stock_estado_suma_en_tipo + sp_general_control_estado_venta: una venta (venta directa
  o POS, ambas en t_facturas) solo puede usar un estado que sume en VENTAS. Se
  engancha en sp_general_control_transacciones, que ya llaman ambos flujos.
- sp_core_nuevaempresa: siembra los tipos de disponibilidad de la empresa nueva.
- Stock Minimo (vista1 y kpi): la cantidad es la disponibilidad REPOSICION.
- Compra directa: el stock mostrado es la existencia fisica total (stock_existencia),
  la misma base con que se pondera el costo. Firmas y columnas de salida no cambian.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'cda7f4a00f8f'
down_revision: Union[str, Sequence[str], None] = '98dc2c8617a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SQL_UPGRADE = [
    r"""CREATE OR REPLACE FUNCTION public.stock_estado_suma_en_tipo(
    p_id_emp     integer,
    p_id_estado  integer,
    p_codigo     varchar)
RETURNS boolean
LANGUAGE plpgsql
STABLE
AS $function$
DECLARE
    v_id_tipo integer;
    v_aporte  integer;
BEGIN
    SELECT t.id INTO v_id_tipo
    FROM public.m_tipodisponibilidad t
    WHERE t.id_emp = p_id_emp AND t.codigo = p_codigo AND t.activo;

    IF v_id_tipo IS NULL THEN
        RAISE EXCEPTION 'ERR_VAL: El tipo de disponibilidad % no existe o esta inactivo para la empresa %',
            p_codigo, p_id_emp;
    END IF;

    -- Aporte de UNA unidad de ese estado a la disponibilidad del tipo:
    -- una linea TOTAL aporta siempre; una linea ESTADO solo si es ese estado.
    SELECT COALESCE(SUM(l.signo * CASE WHEN l.origen = 'TOTAL' THEN 1
                                       WHEN l.id_estado = p_id_estado THEN 1
                                       ELSE 0 END), 0)
    INTO v_aporte
    FROM public.m_tipodisponibilidad_linea l
    WHERE l.id_tipo = v_id_tipo;

    RETURN v_aporte > 0;
END;
$function$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_general_control_estado_venta(IN p_id_trans integer)
LANGUAGE plpgsql
AS $procedure$
DECLARE
    v_estado varchar;
BEGIN
    SELECT e.nom_estado INTO v_estado
    FROM public.t_facturas f
    INNER JOIN public.m_estados e ON e.id = f.id_estado
    WHERE f.id_trans = p_id_trans
      AND NOT public.stock_estado_suma_en_tipo(f.id_emp, f.id_estado, 'VENTAS');

    IF v_estado IS NOT NULL THEN
        RAISE EXCEPTION 'ERR_VAL: El estado "%" no esta disponible para ventas', v_estado;
    END IF;
END;
$procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
 LANGUAGE plpgsql
AS $procedure$
        DECLARE
            v_logs json;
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
            INSERT INTO public.m_motivoajuste (id_emp, cod_motivo, nom_motivo, signo, activo, cta_inventario, fecha_mod, logs)
            VALUES
                (p_id_emp, 'AjusteP+', 'Ajuste Positivo', 1, true, '1310', now(), v_logs),
                (p_id_emp, 'AjusteP-', 'Ajuste Negativo', -1, true, '1310', now(), v_logs);

            -- Tipos de servicio/costeo por defecto (id_costeo=2 es catalogo global, no por-empresa)
            INSERT INTO public.m_tiposervicio (id_emp, cod_servicio, nom_servicio, id_costeo)
            VALUES
                (p_id_emp, 'Producto', 'Producto', 2),
                (p_id_emp, 'Servicio', 'Servicios', 2);

            -- Tipos de disponibilidad por defecto (VENTAS, MOVIMIENTOS, REPOSICION):
            -- debe ir DESPUES de crear el estado 'Disponible' (es el que suma).
            CALL public.sp_stock_sembrar_disponibilidad(p_id_emp);
        END;
        $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_general_control_transacciones(IN p_id_trans integer)
 LANGUAGE plpgsql
AS $procedure$
BEGIN
    -- Solo entra a validar stock si la transaccion realmente toco p_stock; evita
    -- perder tiempo validando cuando no aplica (ej. transacciones que no mueven stock),
    -- y deja el resto de este SP libre para agregar controles de otros modulos
    -- (cartera, etc.) sin que se validen entre si innecesariamente.
    IF EXISTS (SELECT 1 FROM public.p_stock WHERE id_trans = p_id_trans) THEN
        CALL sp_general_control_stock(p_id_trans);
    END IF;

    -- Igual criterio para costo: solo valida si la transaccion realmente toco
    -- p_costos (ej. un traslado dentro de la misma bodega no lo toca a proposito,
    -- ver sp_stock_impacto_trasladobodega).
    IF EXISTS (SELECT 1 FROM public.p_costos WHERE id_trans = p_id_trans) THEN
        CALL sp_general_control_costo(p_id_trans);
    END IF;

    -- Ventas (venta directa y POS, ambas en t_facturas): el estado del documento
    -- debe sumar en el tipo de disponibilidad VENTAS.
    IF EXISTS (SELECT 1 FROM public.t_facturas WHERE id_trans = p_id_trans) THEN
        CALL public.sp_general_control_estado_venta(p_id_trans);
    END IF;

    -- Puedes seguir anadiendo modulos aqui facilmente (sp_control_cartera, etc.)
END;
$procedure$
    """,
    r"""CREATE OR REPLACE FUNCTION public.monitorstock_stockminimo_vista1(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_limit integer, param_pagina integer, param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(negocio character varying, categoria character varying, subcategoria character varying, id_articulo integer, cod_articulo character varying, nom_articulo character varying, unidad character varying, cantidad_disponible integer, stock_minimo integer, stock_maximo integer, faltante integer)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'select
			COALESCE(G.nom_negocio,'''')				as Negocio,
			COALESCE(E.nom_categoria,'''')				as Categoria,
			COALESCE(F.nom_subcategoria,'''')			as SubCategoria,
			A.id_articulo								as IdArticulo,
			A.cod_articulo								as CodArticulo,
			A.nom_articulo								as NomArticulo,
			D.cod_unidad								as Unidad,
			COALESCE(B.cantidad,0)						as CantidadDisponible,
			A.stock_min									as StockMinimo,
			A.stock_max									as StockMaximo,
			(A.stock_min - COALESCE(B.cantidad,0))		as Faltante
			from m_articulos A
			left join (
				SELECT d.id_articulo, CAST(SUM(d.disponible) as integer) as cantidad
				FROM public.stock_disponibilidad(' || param_id_emp || ', ''REPOSICION'') d
				WHERE 1=1';

    IF param_bodega_id <> 0 THEN
        v_sql := v_sql || ' AND d.id_bodega = ' || param_bodega_id;
    END IF;

    v_sql := v_sql || ' GROUP BY d.id_articulo
			) B on A.id_articulo = B.id_articulo
			left join m_unidades D on A.id_unidad=D.id
			left join m_categorias E on A.id_categoria=E.id
			left join m_subcategorias F on A.id_subcategoria=F.id
			left join m_negocios G on A.id_negocio=G.id
			where A.stock_min > 0 AND COALESCE(B.cantidad,0) < A.stock_min';

	IF param_negocio_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_negocio = ' || param_negocio_id;
    END IF;

	IF param_categoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_categoria = ' || param_categoria_id;
    END IF;

	IF param_subcategoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_subcategoria = ' || param_subcategoria_id;
    END IF;

    v_sql := v_sql || ' AND ($1 IS NULL OR array_length($1,1) IS NULL OR A.id_articulo = ANY($1))';

    IF param_incluir_limite THEN
        v_sql := v_sql || ' ORDER BY Faltante DESC LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
    ELSE
        v_sql := v_sql || ' ORDER BY Faltante DESC';
    END IF;

    RETURN QUERY EXECUTE v_sql USING param_articulos;
END;
$function$
    """,
    r"""CREATE OR REPLACE FUNCTION public.monitorstock_stockminimo_kpi(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_articulos integer[] DEFAULT NULL::integer[])
 RETURNS TABLE(totalarticulos integer, totalfaltante numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'select cast(count(*) as integer) totalarticulos, COALESCE(SUM(A.stock_min - COALESCE(B.cantidad,0)),0) as totalfaltante
			from m_articulos A
			left join (
				SELECT d.id_articulo, SUM(d.disponible) as cantidad
				FROM public.stock_disponibilidad(' || param_id_emp || ', ''REPOSICION'') d
				WHERE 1=1';

    IF param_bodega_id <> 0 THEN
        v_sql := v_sql || ' AND d.id_bodega = ' || param_bodega_id;
    END IF;

    v_sql := v_sql || ' GROUP BY d.id_articulo
			) B on A.id_articulo = B.id_articulo
			where A.stock_min > 0 AND COALESCE(B.cantidad,0) < A.stock_min';

	IF param_negocio_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_negocio = ' || param_negocio_id;
    END IF;

	IF param_categoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_categoria = ' || param_categoria_id;
    END IF;

	IF param_subcategoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_subcategoria = ' || param_subcategoria_id;
    END IF;

    v_sql := v_sql || ' AND ($1 IS NULL OR array_length($1,1) IS NULL OR A.id_articulo = ANY($1))';

    RETURN QUERY EXECUTE v_sql USING param_articulos;
END;
$function$
    """,
    r"""CREATE OR REPLACE FUNCTION public.comprasdisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer, param_id_proveedor integer)
 RETURNS TABLE(stock integer, costo numeric, impuesto integer, porcentaje numeric, porc_utilidad numeric, precio_venta_actual numeric, tiene_costo_previo boolean)
 LANGUAGE plpgsql
AS $function$

DECLARE
	v_stock integer;
	v_costo numeric(20,2);
	v_impuesto integer;
	v_porcentaje numeric;
	v_id_emp integer;
	v_id_categoria integer;
	v_id_subcategoria integer;
	v_porc_utilidad numeric;
	v_precio_lista numeric;
	v_incluye_iva boolean;
	v_precio_actual numeric;
	v_costo_previo boolean;
BEGIN

	-- Existencia fisica total (todos los estados y codigos de barra): es la misma
	-- base con que se pondera el costo. La empresa sale del maestro del articulo.
	v_stock := public.stock_existencia(
		(select X.id_emp from m_articulos X where X.id_articulo=param_articulo_id),
		param_bodega_id, param_articulo_id);

	select imp_costo_unitario  from s_costoxbodegas  INTO v_costo
	where id_bodega=param_bodega_id
	and id_articulo=param_articulo_id;

	select A.id_impuesto, B.porc_tasa, A.id_emp, A.id_categoria, A.id_subcategoria
	from m_articulos A
	inner join m_impuesto B on A.id_impuesto=B.id
	INTO v_impuesto, v_porcentaje, v_id_emp, v_id_categoria, v_id_subcategoria
	where A.id_articulo=param_articulo_id;

	if v_id_subcategoria is not null then
		select U.porc_utilidad into v_porc_utilidad
		from m_categoriasxutilidad U
		where U.id_emp=v_id_emp and U.id_categoria=v_id_categoria
		  and U.id_subcategoria=v_id_subcategoria and U.activo=true;
	end if;

	if v_porc_utilidad is null then
		select U.porc_utilidad into v_porc_utilidad
		from m_categoriasxutilidad U
		where U.id_emp=v_id_emp and U.id_categoria=v_id_categoria
		  and U.id_subcategoria is null and U.activo=true;
	end if;

	if v_porc_utilidad is null then
		select C.porc_utilidad_general into v_porc_utilidad
		from m_confcompras C
		where C.id_emp=v_id_emp;
	end if;

	-- Precio vigente en la lista general activa de la empresa del articulo (la
	-- misma que usa Compra Directa para escribir precios, ver
	-- _resolver_lista_general_si_aplica). Se devuelve CON IVA: si la lista es
	-- neta se le suma el IVA del maestro, igual criterio que la venta.
	select S.precio_venta into v_precio_lista
	from s_precioxarticulo S
	inner join m_listaprecio L on L.id_lista=S.id_lista
	where S.id_articulo=param_articulo_id
	  and L.id_emp=v_id_emp and L.es_general=true and L.activo=true;

	if v_precio_lista is not null then
		select C.precio_incluye_iva into v_incluye_iva
		from m_confcomercial C
		where C.id_emp=v_id_emp;

		if coalesce(v_incluye_iva, false) then
			v_precio_actual := v_precio_lista;
		else
			v_precio_actual := round(v_precio_lista * (1 + coalesce(v_porcentaje, 0) / 100.0), 2);
		end if;
	end if;

	select exists (
		select 1 from s_costoxbodegas X
		where X.id_articulo=param_articulo_id and X.imp_costo_unitario > 0
	) into v_costo_previo;

	RETURN QUERY
	SELECT
		COALESCE(v_stock, 0),
		COALESCE(v_costo, 0),
		COALESCE(v_impuesto, 0),
		COALESCE(v_porcentaje, 0),
		v_porc_utilidad,
		v_precio_actual,
		v_costo_previo;
END
$function$
    """,
    r"""CREATE OR REPLACE FUNCTION public.compras_obtener_stock_costo_masivo(p_cadena_articulos text, p_id_bodega integer, p_id_estado integer)
 RETURNS TABLE(idarticulo integer, idcodbarra integer, stock integer, costo numeric)
 LANGUAGE plpgsql
AS $function$
BEGIN
    RETURN QUERY
	--select * from compras_obtener_stock_costo_masivo('10-17;4-5;5-7',1,1)

    WITH Items_Separados AS (
        -- 1. Separamos por ';' para obtener cada pareja "idArticulo-idCodBarra"
        SELECT string_to_table(p_cadena_articulos, ';') AS pareja
    ),
    Items_Parsed AS (
        -- 2. Separamos por '-' para obtener los IDs individuales
        -- split_part(string, delimiter, n_elemento)
        SELECT 
            split_part(pareja, '-', 1)::INTEGER AS v_id_art,
            split_part(pareja, '-', 2)::INTEGER AS v_id_cod
        FROM Items_Separados
        WHERE pareja <> '' -- Evitamos cadenas vacías al final
    )
    -- 3. Hacemos el JOIN con inventarios y costos
    SELECT 
        A.v_id_art,
        A.v_id_cod,
        public.stock_existencia((SELECT bo.id_emp FROM public.m_bodegas bo WHERE bo.id = p_id_bodega), p_id_bodega, A.v_id_art)::INTEGER,
        COALESCE(C.imp_costo_unitario, 0)::NUMERIC
    FROM Items_Parsed A
	left join s_costoxbodegas C ON C.id_bodega=p_id_bodega AND C.id_articulo=A.v_id_art;
	
END;
$function$
    """,
]

# Downgrade: definiciones anteriores (capturadas de la base antes de M2)
SQL_DOWNGRADE = [
    r"""CREATE OR REPLACE PROCEDURE public.sp_core_nuevaempresa(IN p_id_emp integer)
 LANGUAGE plpgsql
AS $procedure$
        DECLARE
            v_logs json;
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
            INSERT INTO public.m_motivoajuste (id_emp, cod_motivo, nom_motivo, signo, activo, cta_inventario, fecha_mod, logs)
            VALUES
                (p_id_emp, 'AjusteP+', 'Ajuste Positivo', 1, true, '1310', now(), v_logs),
                (p_id_emp, 'AjusteP-', 'Ajuste Negativo', -1, true, '1310', now(), v_logs);

            -- Tipos de servicio/costeo por defecto (id_costeo=2 es catalogo global, no por-empresa)
            INSERT INTO public.m_tiposervicio (id_emp, cod_servicio, nom_servicio, id_costeo)
            VALUES
                (p_id_emp, 'Producto', 'Producto', 2),
                (p_id_emp, 'Servicio', 'Servicios', 2);
        END;
        $procedure$
    """,
    r"""CREATE OR REPLACE PROCEDURE public.sp_general_control_transacciones(IN p_id_trans integer)
 LANGUAGE plpgsql
AS $procedure$
BEGIN
    -- Solo entra a validar stock si la transaccion realmente toco p_stock; evita
    -- perder tiempo validando cuando no aplica (ej. transacciones que no mueven stock),
    -- y deja el resto de este SP libre para agregar controles de otros modulos
    -- (cartera, etc.) sin que se validen entre si innecesariamente.
    IF EXISTS (SELECT 1 FROM public.p_stock WHERE id_trans = p_id_trans) THEN
        CALL sp_general_control_stock(p_id_trans);
    END IF;

    -- Igual criterio para costo: solo valida si la transaccion realmente toco
    -- p_costos (ej. un traslado dentro de la misma bodega no lo toca a proposito,
    -- ver sp_stock_impacto_trasladobodega).
    IF EXISTS (SELECT 1 FROM public.p_costos WHERE id_trans = p_id_trans) THEN
        CALL sp_general_control_costo(p_id_trans);
    END IF;

    -- Puedes seguir anadiendo modulos aqui facilmente (sp_control_cartera, etc.)
END;
$procedure$
    """,
    r"""CREATE OR REPLACE FUNCTION public.monitorstock_stockminimo_vista1(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_limit integer, param_pagina integer, param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(negocio character varying, categoria character varying, subcategoria character varying, id_articulo integer, cod_articulo character varying, nom_articulo character varying, unidad character varying, cantidad_disponible integer, stock_minimo integer, stock_maximo integer, faltante integer)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'select
			COALESCE(G.nom_negocio,'''')				as Negocio,
			COALESCE(E.nom_categoria,'''')				as Categoria,
			COALESCE(F.nom_subcategoria,'''')			as SubCategoria,
			A.id_articulo								as IdArticulo,
			A.cod_articulo								as CodArticulo,
			A.nom_articulo								as NomArticulo,
			D.cod_unidad								as Unidad,
			COALESCE(B.cantidad,0)						as CantidadDisponible,
			A.stock_min									as StockMinimo,
			A.stock_max									as StockMaximo,
			(A.stock_min - COALESCE(B.cantidad,0))		as Faltante
			from m_articulos A
			left join (
				SELECT id_articulo, CAST(SUM(cantidad) as integer) as cantidad
				FROM s_stkbodegas
				WHERE 1=1 AND id_emp = ' || param_id_emp;

    IF param_bodega_id <> 0 THEN
        v_sql := v_sql || ' AND id_bodega = ' || param_bodega_id;
    END IF;

    v_sql := v_sql || ' GROUP BY id_articulo
			) B on A.id_articulo = B.id_articulo
			left join m_unidades D on A.id_unidad=D.id
			left join m_categorias E on A.id_categoria=E.id
			left join m_subcategorias F on A.id_subcategoria=F.id
			left join m_negocios G on A.id_negocio=G.id
			where A.stock_min > 0 AND COALESCE(B.cantidad,0) < A.stock_min';

	IF param_negocio_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_negocio = ' || param_negocio_id;
    END IF;

	IF param_categoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_categoria = ' || param_categoria_id;
    END IF;

	IF param_subcategoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_subcategoria = ' || param_subcategoria_id;
    END IF;

    v_sql := v_sql || ' AND ($1 IS NULL OR array_length($1,1) IS NULL OR A.id_articulo = ANY($1))';

    IF param_incluir_limite THEN
        v_sql := v_sql || ' ORDER BY Faltante DESC LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
    ELSE
        v_sql := v_sql || ' ORDER BY Faltante DESC';
    END IF;

    RETURN QUERY EXECUTE v_sql USING param_articulos;
END;
$function$
    """,
    r"""CREATE OR REPLACE FUNCTION public.monitorstock_stockminimo_kpi(param_id_emp integer, param_bodega_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_articulos integer[] DEFAULT NULL::integer[])
 RETURNS TABLE(totalarticulos integer, totalfaltante numeric)
 LANGUAGE plpgsql
AS $function$
DECLARE
    v_sql TEXT;
BEGIN
    v_sql := 'select cast(count(*) as integer) totalarticulos, COALESCE(SUM(A.stock_min - COALESCE(B.cantidad,0)),0) as totalfaltante
			from m_articulos A
			left join (
				SELECT id_articulo, SUM(cantidad) as cantidad
				FROM s_stkbodegas
				WHERE 1=1 AND id_emp = ' || param_id_emp;

    IF param_bodega_id <> 0 THEN
        v_sql := v_sql || ' AND id_bodega = ' || param_bodega_id;
    END IF;

    v_sql := v_sql || ' GROUP BY id_articulo
			) B on A.id_articulo = B.id_articulo
			where A.stock_min > 0 AND COALESCE(B.cantidad,0) < A.stock_min';

	IF param_negocio_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_negocio = ' || param_negocio_id;
    END IF;

	IF param_categoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_categoria = ' || param_categoria_id;
    END IF;

	IF param_subcategoria_id <> 0 THEN
        v_sql := v_sql || ' AND A.id_subcategoria = ' || param_subcategoria_id;
    END IF;

    v_sql := v_sql || ' AND ($1 IS NULL OR array_length($1,1) IS NULL OR A.id_articulo = ANY($1))';

    RETURN QUERY EXECUTE v_sql USING param_articulos;
END;
$function$
    """,
    r"""CREATE OR REPLACE FUNCTION public.comprasdisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer, param_id_proveedor integer)
 RETURNS TABLE(stock integer, costo numeric, impuesto integer, porcentaje numeric, porc_utilidad numeric, precio_venta_actual numeric, tiene_costo_previo boolean)
 LANGUAGE plpgsql
AS $function$

DECLARE
	v_stock integer;
	v_costo numeric(20,2);
	v_impuesto integer;
	v_porcentaje numeric;
	v_id_emp integer;
	v_id_categoria integer;
	v_id_subcategoria integer;
	v_porc_utilidad numeric;
	v_precio_lista numeric;
	v_incluye_iva boolean;
	v_precio_actual numeric;
	v_costo_previo boolean;
BEGIN

	select cantidad from s_stkbodegas INTO v_stock
	where id_bodega=param_bodega_id
	and id_estado=param_estado_id
	and id_articulo=param_articulo_id
	and id_codbarra=param_id_codbarra;

	select imp_costo_unitario  from s_costoxbodegas  INTO v_costo
	where id_bodega=param_bodega_id
	and id_articulo=param_articulo_id;

	select A.id_impuesto, B.porc_tasa, A.id_emp, A.id_categoria, A.id_subcategoria
	from m_articulos A
	inner join m_impuesto B on A.id_impuesto=B.id
	INTO v_impuesto, v_porcentaje, v_id_emp, v_id_categoria, v_id_subcategoria
	where A.id_articulo=param_articulo_id;

	if v_id_subcategoria is not null then
		select U.porc_utilidad into v_porc_utilidad
		from m_categoriasxutilidad U
		where U.id_emp=v_id_emp and U.id_categoria=v_id_categoria
		  and U.id_subcategoria=v_id_subcategoria and U.activo=true;
	end if;

	if v_porc_utilidad is null then
		select U.porc_utilidad into v_porc_utilidad
		from m_categoriasxutilidad U
		where U.id_emp=v_id_emp and U.id_categoria=v_id_categoria
		  and U.id_subcategoria is null and U.activo=true;
	end if;

	if v_porc_utilidad is null then
		select C.porc_utilidad_general into v_porc_utilidad
		from m_confcompras C
		where C.id_emp=v_id_emp;
	end if;

	-- Precio vigente en la lista general activa de la empresa del articulo (la
	-- misma que usa Compra Directa para escribir precios, ver
	-- _resolver_lista_general_si_aplica). Se devuelve CON IVA: si la lista es
	-- neta se le suma el IVA del maestro, igual criterio que la venta.
	select S.precio_venta into v_precio_lista
	from s_precioxarticulo S
	inner join m_listaprecio L on L.id_lista=S.id_lista
	where S.id_articulo=param_articulo_id
	  and L.id_emp=v_id_emp and L.es_general=true and L.activo=true;

	if v_precio_lista is not null then
		select C.precio_incluye_iva into v_incluye_iva
		from m_confcomercial C
		where C.id_emp=v_id_emp;

		if coalesce(v_incluye_iva, false) then
			v_precio_actual := v_precio_lista;
		else
			v_precio_actual := round(v_precio_lista * (1 + coalesce(v_porcentaje, 0) / 100.0), 2);
		end if;
	end if;

	select exists (
		select 1 from s_costoxbodegas X
		where X.id_articulo=param_articulo_id and X.imp_costo_unitario > 0
	) into v_costo_previo;

	RETURN QUERY
	SELECT
		COALESCE(v_stock, 0),
		COALESCE(v_costo, 0),
		COALESCE(v_impuesto, 0),
		COALESCE(v_porcentaje, 0),
		v_porc_utilidad,
		v_precio_actual,
		v_costo_previo;
END
$function$
    """,
    r"""CREATE OR REPLACE FUNCTION public.compras_obtener_stock_costo_masivo(p_cadena_articulos text, p_id_bodega integer, p_id_estado integer)
 RETURNS TABLE(idarticulo integer, idcodbarra integer, stock integer, costo numeric)
 LANGUAGE plpgsql
AS $function$
BEGIN
    RETURN QUERY
	--select * from compras_obtener_stock_costo_masivo('10-17;4-5;5-7',1,1)

    WITH Items_Separados AS (
        -- 1. Separamos por ';' para obtener cada pareja "idArticulo-idCodBarra"
        SELECT string_to_table(p_cadena_articulos, ';') AS pareja
    ),
    Items_Parsed AS (
        -- 2. Separamos por '-' para obtener los IDs individuales
        -- split_part(string, delimiter, n_elemento)
        SELECT 
            split_part(pareja, '-', 1)::INTEGER AS v_id_art,
            split_part(pareja, '-', 2)::INTEGER AS v_id_cod
        FROM Items_Separados
        WHERE pareja <> '' -- Evitamos cadenas vacías al final
    )
    -- 3. Hacemos el JOIN con inventarios y costos
    SELECT 
        A.v_id_art,
        A.v_id_cod,
        COALESCE(B.cantidad, 0)::INTEGER,
        COALESCE(C.imp_costo_unitario, 0)::NUMERIC
    FROM Items_Parsed A
	left join s_stkbodegas B ON B.id_bodega=p_id_bodega AND B.id_estado=p_id_estado AND B.id_articulo=A.v_id_art AND B.id_codbarra=A.v_id_cod
	left join s_costoxbodegas C ON C.id_bodega=p_id_bodega AND C.id_articulo=A.v_id_art;
	
END;
$function$
    """,
    "DROP PROCEDURE public.sp_general_control_estado_venta(integer)",
    "DROP FUNCTION public.stock_estado_suma_en_tipo(integer, integer, varchar)",
]


def upgrade() -> None:
    for sql in SQL_UPGRADE:
        op.execute(sql)


def downgrade() -> None:
    # el orden importa: primero se restauran las rutinas que llaman a las nuevas
    for sql in SQL_DOWNGRADE:
        op.execute(sql)
