"""comprasdisponiblexbodega: devuelve precio de venta vigente (con IVA) y si el articulo ya tuvo costo

Revision ID: a4c8e2f6b9d1
Revises: 9b5d3e7a2c18
Create Date: 2026-10-14 00:00:00.000000

Compra Directa sugeria siempre Precio Venta = costo x (1 + utilidad). Para un
articulo que YA se habia comprado, eso pisaba un precio vigente con una formula.
Nueva regla del formulario:
- articulo nuevo (sin costo previo): se mantiene la formula costo x utilidad.
- articulo con costo previo: se carga el precio de venta VIGENTE tal cual (sin
  formula) y el markup se calcula contra el costo nuevo, para que el usuario
  vea si el margen bajo y decida.

La funcion devuelve dos columnas nuevas para eso:
- precio_venta_actual: precio vigente en la lista general activa de la empresa
  del articulo, SIEMPRE con IVA (Compra captura el precio con IVA): si la
  empresa guarda sus listas netas (m_confcomercial.precio_incluye_iva = false)
  se le suma el IVA del maestro del articulo. NULL si no hay precio cargado.
- tiene_costo_previo: true si el articulo ya tiene costo > 0 en alguna bodega
  (la lista de precios es de la empresa, no de la bodega: comprar por primera
  vez en otra bodega no lo vuelve un articulo nuevo).

Cambia el tipo de retorno, asi que requiere DROP FUNCTION (CREATE OR REPLACE
no lo permite).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'a4c8e2f6b9d1'
down_revision = '9b5d3e7a2c18'
branch_labels = None
depends_on = None


_FIRMA = ("public.comprasdisponiblexbodega("
          "param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, "
          "param_estado_id integer, param_id_proveedor integer)")


def upgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {_FIRMA}")
    op.execute("""
CREATE OR REPLACE FUNCTION public.comprasdisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer, param_id_proveedor integer)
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
    """)


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {_FIRMA}")
    op.execute("""
CREATE OR REPLACE FUNCTION public.comprasdisponiblexbodega(param_articulo_id integer, param_id_codbarra integer, param_bodega_id integer, param_estado_id integer, param_id_proveedor integer)
 RETURNS TABLE(stock integer, costo numeric, impuesto integer, porcentaje numeric, porc_utilidad numeric)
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

	RETURN QUERY
	SELECT
		COALESCE(v_stock, 0),
		COALESCE(v_costo, 0),
		COALESCE(v_impuesto, 0),
		COALESCE(v_porcentaje, 0),
		v_porc_utilidad;
END
$function$
    """)
