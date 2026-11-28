"""comercial: el reporte de precios muestra los articulos sin precio para poder fijarles el primero

Revision ID: e7a3c9b5d216
Revises: f3b9d1a7c845
Create Date: 2026-11-21 00:00:00.000000

Spec: docs/tecnica/specs/stock/articulos-servicio.md (precio de servicios)

El reporte (monitorventas_precio y su KPI) solo listaba los articulos que ya tenian una fila en alguna lista:
uno sin precio salia como "Sin Lista" con lista 0 (boton de editar deshabilitado) y, al filtrar por una lista, ni
aparecia. No habia forma de fijar el primer precio desde el reporte.

- Con una lista elegida: se listan TODOS los articulos con su precio en esa lista; los que no tienen, con
  precio 0 y esa lista (se puede editar). Se valida que la lista sea de la empresa.
- Sin lista: igual que antes, pero un articulo sin ningun precio aparece bajo la lista general activa de la
  empresa (en vez de "Sin Lista"), tambien editable.
- Orden estable (lista, codigo, id): el original ordenaba solo por lista y la paginacion podia repetir filas.

Mismas firmas y columnas: CREATE OR REPLACE. El downgrade restaura las definiciones anteriores.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'e7a3c9b5d216'
down_revision = 'f3b9d1a7c845'
branch_labels = None
depends_on = None


_VISTA_NUEVA = """
CREATE OR REPLACE FUNCTION public.monitorventas_precio(param_id_emp integer, param_lista_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_limit integer, param_pagina integer, param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(negocio character varying, idlista integer, lista character varying, categoria character varying, subcategoria character varying, idarticulo integer, cod_articulo character varying, nom_articulo character varying, precio numeric)
 LANGUAGE plpgsql
AS $function$
            DECLARE
                v_sql TEXT;
                v_b_lista TEXT;
                v_gl TEXT;
            BEGIN
                -- Con una lista elegida solo se miran los precios de ESA lista y los articulos que no tienen
                -- precio en ella siguen apareciendo (con precio 0) para poder fijarles el primero; sin lista,
                -- un articulo sin ningun precio aparece bajo la lista general activa.
                v_b_lista := CASE WHEN param_lista_id <> 0 THEN ' AND A.id_lista = ' || param_lista_id ELSE '' END;
                v_gl := CASE WHEN param_lista_id <> 0 THEN 'id_lista = ' || param_lista_id ELSE 'es_general = true AND activo = true' END;
                v_sql := 'select
                        COALESCE(G.nom_negocio,'''')                  as Negocio,
                        COALESCE(B.id_lista, GL.gl_id, 0)               as idlista,
                        COALESCE(B.NomLista, GL.gl_nombre, ''Sin Lista'') as NomLista,
                        COALESCE(E.nom_categoria,'''')                 as categoria,
                        COALESCE(F.nom_subcategoria,'''')              as subCategoria,
                        COALESCE(a.id_articulo,0)                     as idarticulo,
                        a.cod_articulo                                as CodArticulo,
                        a.nom_articulo                                as NomArticulo,
                        COALESCE(B.precio_venta,0)                    as Precio
                        from m_articulos A
                        left join (
                            SELECT A.id_lista, C.nombre as NomLista,
                            A.id_articulo, A.precio_venta
                            FROM s_precioxarticulo A
                            INNER JOIN m_listaprecio C on A.id_lista=C.id_lista
                            WHERE C.id_cliente IS NULL' || v_b_lista || '
                        ) B on A.id_articulo=B.id_articulo
                        left join (
                            SELECT id_lista AS gl_id, nombre AS gl_nombre
                            FROM m_listaprecio
                            WHERE id_emp = ' || param_id_emp || ' AND id_cliente IS NULL AND ' || v_gl || '
                            ORDER BY id_lista LIMIT 1
                        ) GL on B.id_lista IS NULL
                        left join m_categorias E on A.id_categoria=E.id
                        left join m_subcategorias F on A.id_subcategoria=F.id
                        left join m_negocios G on A.id_negocio=G.id
                        where 1=1 AND G.id_emp = ' || param_id_emp;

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
                    v_sql := v_sql || ' ORDER BY COALESCE(B.NomLista, GL.gl_nombre), A.cod_articulo, A.id_articulo LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
                ELSE
                    v_sql := v_sql || ' ORDER BY COALESCE(B.NomLista, GL.gl_nombre), A.cod_articulo, A.id_articulo';
                END IF;

                RETURN QUERY EXECUTE v_sql USING param_articulos;
            END;
        $function$

"""
_KPI_NUEVO = """
CREATE OR REPLACE FUNCTION public.monitorventas_kpi_precio(param_id_emp integer, param_lista_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_articulos integer[] DEFAULT NULL::integer[])
 RETURNS TABLE(totalarticulos integer)
 LANGUAGE plpgsql
AS $function$
            DECLARE
                v_sql TEXT;
                v_b_lista TEXT;
            BEGIN
                v_b_lista := CASE WHEN param_lista_id <> 0 THEN ' AND A.id_lista = ' || param_lista_id ELSE '' END;
                v_sql := 'select cast(count(A.id_articulo) as integer) totalarticulos from
                            m_articulos A
                            left join (SELECT A.id_lista, A.id_articulo
                                        FROM s_precioxarticulo A
                                        INNER JOIN m_listaprecio C on A.id_lista=C.id_lista
                                        WHERE C.id_cliente IS NULL' || v_b_lista || ') B on A.id_articulo=B.id_articulo
                            left join m_negocios G on A.id_negocio=G.id
                            where 1=1 AND G.id_emp = ' || param_id_emp;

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

"""
_VISTA_ANTERIOR = """
CREATE OR REPLACE FUNCTION public.monitorventas_precio(param_id_emp integer, param_lista_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_limit integer, param_pagina integer, param_articulos integer[] DEFAULT NULL::integer[], param_incluir_limite boolean DEFAULT true)
 RETURNS TABLE(negocio character varying, idlista integer, lista character varying, categoria character varying, subcategoria character varying, idarticulo integer, cod_articulo character varying, nom_articulo character varying, precio numeric)
 LANGUAGE plpgsql
AS $function$
            DECLARE
                v_sql TEXT;
            BEGIN
                v_sql := 'select
                        COALESCE(G.nom_negocio,'''')                  as Negocio,
                        COALESCE(id_lista,0)                          as idlista,
                        COALESCE(NomLista,''Sin Lista'')               as NomLista,
                        COALESCE(E.nom_categoria,'''')                 as categoria,
                        COALESCE(F.nom_subcategoria,'''')              as subCategoria,
                        COALESCE(a.id_articulo,0)                     as idarticulo,
                        a.cod_articulo                                as CodArticulo,
                        a.nom_articulo                                as NomArticulo,
                        COALESCE(B.precio_venta,0)                    as Precio
                        from m_articulos A
                        left join (
                            SELECT A.id_lista, C.nombre as NomLista,
                            A.id_articulo, A.precio_venta
                            FROM s_precioxarticulo A
                            INNER JOIN m_listaprecio C on A.id_lista=C.id_lista
                            WHERE C.id_cliente IS NULL
                        ) B on A.id_articulo=B.id_articulo
                        left join m_categorias E on A.id_categoria=E.id
                        left join m_subcategorias F on A.id_subcategoria=F.id
                        left join m_negocios G on A.id_negocio=G.id
                        where 1=1 AND G.id_emp = ' || param_id_emp;

                IF param_lista_id <> 0 THEN
                    v_sql := v_sql || ' AND B.id_lista = ' || param_lista_id;
                END IF;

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
                    v_sql := v_sql || ' ORDER BY B.NomLista LIMIT ' || param_limit || ' OFFSET ' || param_pagina;
                ELSE
                    v_sql := v_sql || ' ORDER BY B.NomLista';
                END IF;

                RETURN QUERY EXECUTE v_sql USING param_articulos;
            END;
        $function$

"""
_KPI_ANTERIOR = """
CREATE OR REPLACE FUNCTION public.monitorventas_kpi_precio(param_id_emp integer, param_lista_id integer, param_negocio_id integer, param_categoria_id integer, param_subcategoria_id integer, param_articulos integer[] DEFAULT NULL::integer[])
 RETURNS TABLE(totalarticulos integer)
 LANGUAGE plpgsql
AS $function$
            DECLARE
                v_sql TEXT;
            BEGIN
                v_sql := 'select cast(count(A.id_articulo) as integer) totalarticulos from
                            m_articulos A
                            left join (SELECT A.id_lista, A.id_articulo
                                        FROM s_precioxarticulo A
                                        INNER JOIN m_listaprecio C on A.id_lista=C.id_lista
                                        WHERE C.id_cliente IS NULL) B on A.id_articulo=B.id_articulo
                            left join m_negocios G on A.id_negocio=G.id
                            where 1=1 AND G.id_emp = ' || param_id_emp;

                IF param_lista_id <> 0 THEN
                    v_sql := v_sql || ' AND B.id_lista = ' || param_lista_id;
                END IF;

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

"""


def upgrade() -> None:
    op.execute(_VISTA_NUEVA)
    op.execute(_KPI_NUEVO)


def downgrade() -> None:
    op.execute(_KPI_ANTERIOR)
    op.execute(_VISTA_ANTERIOR)
