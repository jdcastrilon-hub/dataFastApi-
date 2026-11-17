"""contabilidad fase 0: catalogos (7 tablas), modulo CON y menus contenedores

Revision ID: a1c0de0b7f31
Revises: d3a7b9e1f452

Spec: docs/tecnica/specs/contabilidad/fase-0-catalogos.md (y modelo-contable.md).

Tablas (todas con id_emp y UNIQUE (id_emp, codigo)):
  m_auxiliarcontable  perfil de analisis de un grupo de cuentas (titular/documento/vencimiento)
  m_rubro             lineas de estados financieros (jerarquico)
  m_cuentacontable    plan de cuentas (arbol); solo las imputables llevan auxiliar
  m_centrocosto       centros de costo (jerarquico)
  m_tipocomprobante   FV, FC, RC... (el consecutivo vivira en md_numeradores)
  m_grupocontable     perfil contable del articulo (cuentas por rol)
  m_confcontable      configuracion por empresa (singleton)

Las FK entre catalogos son COMPUESTAS (id_emp, id) -> (id_emp, id): una cuenta no puede
apuntar a un auxiliar/rubro/padre de otra empresa aunque el codigo del cliente lo intente.
Con MATCH SIMPLE una columna nula en la FK no se valida (padre/rubro opcionales).

NO crea ledger ni snapshots (fase 1+). Tampoco crea las hojas del menu: esas se registran
con el mismo servicio de POST /core/menu/agregar (para que lleven sus md_menu_permisos).
Aqui solo van el modulo CON y los contenedores (raiz, Configuracion, Catalogos), igual que
TES/PRE.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a1c0de0b7f31'
down_revision: Union[str, Sequence[str], None] = 'd3a7b9e1f452'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ auxiliares
    op.execute("""
        CREATE TABLE public.m_auxiliarcontable (
            id                    serial        NOT NULL,
            id_emp                integer       NOT NULL,
            codigo                varchar(15)   NOT NULL,
            nombre                varchar(100)  NOT NULL,
            tipo                  varchar(12)   NOT NULL,
            analiza_titular       boolean       NOT NULL DEFAULT false,
            tipo_titular          varchar(10),
            analiza_documento     boolean       NOT NULL DEFAULT false,
            analiza_vencimiento   boolean       NOT NULL DEFAULT false,
            signo                 smallint      NOT NULL DEFAULT 1,
            es_disponible         boolean       NOT NULL DEFAULT false,
            es_conciliable        boolean       NOT NULL DEFAULT false,
            exige_centro_costo    boolean       NOT NULL DEFAULT false,
            exige_negocio         boolean       NOT NULL DEFAULT false,
            activo                boolean       NOT NULL DEFAULT true,
            fecha_mod             timestamp     NOT NULL DEFAULT now(),
            logs                  json,
            CONSTRAINT m_auxiliarcontable_pkey PRIMARY KEY (id),
            CONSTRAINT m_auxiliarcontable_unique UNIQUE (id_emp, codigo),
            CONSTRAINT m_auxiliarcontable_emp_id UNIQUE (id_emp, id),
            CONSTRAINT m_auxiliarcontable_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT ck_m_auxiliarcontable_tipo CHECK (tipo IN ('DISPONIBLE','DEUDORES','ACREEDORES','IMPUESTOS','BIENES','IMPUTACION')),
            CONSTRAINT ck_m_auxiliarcontable_tipotit CHECK (tipo_titular IS NULL OR tipo_titular IN ('CLIENTE','PROVEEDOR','EMPLEADO','CUALQUIERA')),
            CONSTRAINT ck_m_auxiliarcontable_signo CHECK (signo IN (1, -1)),
            -- vencimiento => documento => titular; tipo_titular solo cuando analiza titular
            CONSTRAINT ck_m_auxiliarcontable_cadena CHECK (
                (NOT analiza_vencimiento OR analiza_documento) AND (NOT analiza_documento OR analiza_titular)),
            CONSTRAINT ck_m_auxiliarcontable_titular CHECK ((analiza_titular AND tipo_titular IS NOT NULL) OR (NOT analiza_titular AND tipo_titular IS NULL))
        )
    """)

    # ------------------------------------------------------------------ rubros
    op.execute("""
        CREATE TABLE public.m_rubro (
            id                    serial        NOT NULL,
            id_emp                integer       NOT NULL,
            codigo                varchar(15)   NOT NULL,
            nombre                varchar(100)  NOT NULL,
            id_padre              integer,
            estado                varchar(10)   NOT NULL,
            orden                 integer       NOT NULL DEFAULT 0,
            signo_presentacion    smallint      NOT NULL DEFAULT 1,
            activo                boolean       NOT NULL DEFAULT true,
            fecha_mod             timestamp     NOT NULL DEFAULT now(),
            logs                  json,
            CONSTRAINT m_rubro_pkey PRIMARY KEY (id),
            CONSTRAINT m_rubro_unique UNIQUE (id_emp, codigo),
            CONSTRAINT m_rubro_emp_id UNIQUE (id_emp, id),
            CONSTRAINT m_rubro_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT m_rubro_padre_fkey FOREIGN KEY (id_emp, id_padre) REFERENCES public.m_rubro (id_emp, id),
            CONSTRAINT ck_m_rubro_estado CHECK (estado IN ('BALANCE','RESULTADOS')),
            CONSTRAINT ck_m_rubro_signo CHECK (signo_presentacion IN (1, -1)),
            CONSTRAINT ck_m_rubro_padre_propio CHECK (id_padre IS NULL OR id_padre <> id)
        )
    """)

    # ------------------------------------------------------------------ cuentas
    op.execute("""
        CREATE TABLE public.m_cuentacontable (
            id                    serial        NOT NULL,
            id_emp                integer       NOT NULL,
            codigo                varchar(20)   NOT NULL,
            nombre                varchar(150)  NOT NULL,
            id_padre              integer,
            nivel                 smallint      NOT NULL DEFAULT 1,
            tipo                  varchar(12)   NOT NULL,
            naturaleza            char(1)       NOT NULL,
            imputable             boolean       NOT NULL DEFAULT false,
            id_auxiliar           integer,
            exige_centro_costo    boolean,
            exige_negocio         boolean,
            id_rubro              integer,
            cod_niif              varchar(20),
            id_moneda             integer,
            activo                boolean       NOT NULL DEFAULT true,
            fecha_mod             timestamp     NOT NULL DEFAULT now(),
            logs                  json,
            CONSTRAINT m_cuentacontable_pkey PRIMARY KEY (id),
            CONSTRAINT m_cuentacontable_unique UNIQUE (id_emp, codigo),
            CONSTRAINT m_cuentacontable_emp_id UNIQUE (id_emp, id),
            CONSTRAINT m_cuentacontable_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT m_cuentacontable_padre_fkey FOREIGN KEY (id_emp, id_padre) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT m_cuentacontable_auxiliar_fkey FOREIGN KEY (id_emp, id_auxiliar) REFERENCES public.m_auxiliarcontable (id_emp, id),
            CONSTRAINT m_cuentacontable_rubro_fkey FOREIGN KEY (id_emp, id_rubro) REFERENCES public.m_rubro (id_emp, id),
            CONSTRAINT m_cuentacontable_moneda_fkey FOREIGN KEY (id_moneda) REFERENCES public.m_moneda (id),
            CONSTRAINT ck_m_cuentacontable_tipo CHECK (tipo IN ('ACTIVO','INVENTARIO','ACTIVO_FIJO','PASIVO','PATRIMONIO','INGRESO','GASTO','COSTO','ORDEN','NOCONTABLE')),
            CONSTRAINT ck_m_cuentacontable_naturaleza CHECK (naturaleza IN ('D','C')),
            -- solo las imputables llevan auxiliar; las agrupadoras no
            CONSTRAINT ck_m_cuentacontable_auxiliar CHECK ((imputable AND id_auxiliar IS NOT NULL) OR (NOT imputable AND id_auxiliar IS NULL)),
            CONSTRAINT ck_m_cuentacontable_padre_propio CHECK (id_padre IS NULL OR id_padre <> id)
        )
    """)
    op.execute("CREATE INDEX ix_m_cuentacontable_emp_padre ON public.m_cuentacontable (id_emp, id_padre)")

    # ------------------------------------------------------------------ centros de costo
    op.execute("""
        CREATE TABLE public.m_centrocosto (
            id                    serial        NOT NULL,
            id_emp                integer       NOT NULL,
            codigo                varchar(15)   NOT NULL,
            nombre                varchar(100)  NOT NULL,
            id_padre              integer,
            nivel                 smallint      NOT NULL DEFAULT 1,
            imputable             boolean       NOT NULL DEFAULT true,
            id_sucursal           integer,
            activo                boolean       NOT NULL DEFAULT true,
            fecha_mod             timestamp     NOT NULL DEFAULT now(),
            logs                  json,
            CONSTRAINT m_centrocosto_pkey PRIMARY KEY (id),
            CONSTRAINT m_centrocosto_unique UNIQUE (id_emp, codigo),
            CONSTRAINT m_centrocosto_emp_id UNIQUE (id_emp, id),
            CONSTRAINT m_centrocosto_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT m_centrocosto_padre_fkey FOREIGN KEY (id_emp, id_padre) REFERENCES public.m_centrocosto (id_emp, id),
            CONSTRAINT m_centrocosto_sucursal_fkey FOREIGN KEY (id_sucursal) REFERENCES public.m_sucursales (id),
            CONSTRAINT ck_m_centrocosto_padre_propio CHECK (id_padre IS NULL OR id_padre <> id)
        )
    """)

    # ------------------------------------------------------------------ tipos de comprobante
    op.execute("""
        CREATE TABLE public.m_tipocomprobante (
            id                    serial        NOT NULL,
            id_emp                integer       NOT NULL,
            codigo                varchar(4)    NOT NULL,
            nombre                varchar(80)   NOT NULL,
            origen                varchar(8)    NOT NULL DEFAULT 'MANUAL',
            documento_sistema     varchar(16),
            permite_manual        boolean       NOT NULL DEFAULT false,
            activo                boolean       NOT NULL DEFAULT true,
            fecha_mod             timestamp     NOT NULL DEFAULT now(),
            logs                  json,
            CONSTRAINT m_tipocomprobante_pkey PRIMARY KEY (id),
            CONSTRAINT m_tipocomprobante_unique UNIQUE (id_emp, codigo),
            CONSTRAINT m_tipocomprobante_emp_id UNIQUE (id_emp, id),
            CONSTRAINT m_tipocomprobante_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT ck_m_tipocomprobante_origen CHECK (origen IN ('SISTEMA','MANUAL'))
        )
    """)

    # ------------------------------------------------------------------ grupos contables
    op.execute("""
        CREATE TABLE public.m_grupocontable (
            id                          serial        NOT NULL,
            id_emp                      integer       NOT NULL,
            codigo                      varchar(15)   NOT NULL,
            nombre                      varchar(100)  NOT NULL,
            id_cuenta_inventario        integer,
            id_cuenta_ingreso           integer,
            id_cuenta_costo             integer,
            id_cuenta_devolucion_venta  integer,
            id_cuenta_gasto             integer,
            activo                      boolean       NOT NULL DEFAULT true,
            fecha_mod                   timestamp     NOT NULL DEFAULT now(),
            logs                        json,
            CONSTRAINT m_grupocontable_pkey PRIMARY KEY (id),
            CONSTRAINT m_grupocontable_unique UNIQUE (id_emp, codigo),
            CONSTRAINT m_grupocontable_emp_id UNIQUE (id_emp, id),
            CONSTRAINT m_grupocontable_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT m_grupocontable_inventario_fkey FOREIGN KEY (id_emp, id_cuenta_inventario) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT m_grupocontable_ingreso_fkey FOREIGN KEY (id_emp, id_cuenta_ingreso) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT m_grupocontable_costo_fkey FOREIGN KEY (id_emp, id_cuenta_costo) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT m_grupocontable_devolucion_fkey FOREIGN KEY (id_emp, id_cuenta_devolucion_venta) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT m_grupocontable_gasto_fkey FOREIGN KEY (id_emp, id_cuenta_gasto) REFERENCES public.m_cuentacontable (id_emp, id)
        )
    """)

    # ------------------------------------------------------------------ configuracion (singleton)
    op.execute("""
        CREATE TABLE public.m_confcontable (
            id_emp                integer       NOT NULL,
            nivel_uso             varchar(12)   NOT NULL DEFAULT 'BASICO',
            usa_centro_costo      boolean       NOT NULL DEFAULT false,
            usa_negocio           boolean       NOT NULL DEFAULT false,
            usa_sucursal          boolean       NOT NULL DEFAULT false,
            fecha_inicio          date,
            cerrado_hasta         date,
            id_cuenta_redondeo    integer,
            tolerancia_redondeo   numeric(12,2) NOT NULL DEFAULT 0,
            id_cuenta_resultado   integer,
            id_cuenta_utilidades  integer,
            plantilla_aplicada    varchar(30),
            fecha_mod             timestamp     NOT NULL DEFAULT now(),
            logs                  json,
            CONSTRAINT m_confcontable_pkey PRIMARY KEY (id_emp),
            CONSTRAINT m_confcontable_id_emp_fkey FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT m_confcontable_redondeo_fkey FOREIGN KEY (id_emp, id_cuenta_redondeo) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT m_confcontable_resultado_fkey FOREIGN KEY (id_emp, id_cuenta_resultado) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT m_confcontable_utilidades_fkey FOREIGN KEY (id_emp, id_cuenta_utilidades) REFERENCES public.m_cuentacontable (id_emp, id),
            CONSTRAINT ck_m_confcontable_nivel CHECK (nivel_uso IN ('BASICO','INTERMEDIO','COMPLETO')),
            CONSTRAINT ck_m_confcontable_tol CHECK (tolerancia_redondeo >= 0)
        )
    """)

    # ------------------------------------------------------------------ modulo y menus contenedores
    op.execute("""
        INSERT INTO public.md_modulo (codigo, nombre, descripcion, icono, orden, activo)
        VALUES ('CON', 'CONTABILIDAD', NULL, 'account_balance', 8, true)
    """)
    op.execute("""
        INSERT INTO public.md_menu (id_modulo, codigo, nombre, descripcion, ruta, icono, id_padre, orden, visible, activo, es_contenedor)
        SELECT m.id_modulo, 'CON', 'CONTABILIDAD', NULL, '', 'account_balance', NULL, 7, true, true, false
        FROM public.md_modulo m WHERE m.codigo = 'CON'
    """)
    op.execute("""
        INSERT INTO public.md_menu (id_modulo, codigo, nombre, descripcion, ruta, icono, id_padre, orden, visible, activo, es_contenedor)
        SELECT m.id_modulo, 'CON_CFG', 'Configuracion', NULL, NULL, NULL,
               (SELECT id_menu FROM public.md_menu WHERE codigo = 'CON'), 1, true, true, false
        FROM public.md_modulo m WHERE m.codigo = 'CON'
    """)
    op.execute("""
        INSERT INTO public.md_menu (id_modulo, codigo, nombre, descripcion, ruta, icono, id_padre, orden, visible, activo, es_contenedor)
        SELECT m.id_modulo, 'CON_MAE', 'Catalogos', NULL, NULL, NULL,
               (SELECT id_menu FROM public.md_menu WHERE codigo = 'CON'), 2, true, true, false
        FROM public.md_modulo m WHERE m.codigo = 'CON'
    """)


def downgrade() -> None:
    # Menus (hojas y contenedores), activaciones por empresa y modulo
    op.execute("""
        DELETE FROM public.md_rol_permiso WHERE id_menu_permiso IN (
            SELECT mp.id_menu_permiso FROM public.md_menu_permisos mp
            JOIN public.md_menu mn ON mn.id_menu = mp.id_menu
            JOIN public.md_modulo mo ON mo.id_modulo = mn.id_modulo WHERE mo.codigo = 'CON')
    """)
    op.execute("""
        DELETE FROM public.md_menu_permisos WHERE id_menu IN (
            SELECT mn.id_menu FROM public.md_menu mn
            JOIN public.md_modulo mo ON mo.id_modulo = mn.id_modulo WHERE mo.codigo = 'CON')
    """)
    # hojas primero (tienen padre), luego contenedores
    op.execute("""
        DELETE FROM public.md_menu WHERE codigo IN
            ('CON_CONF', 'CON_CIERRE', 'CON_CTA', 'CON_AUX', 'CON_RUB', 'CON_CC', 'CON_TCOMP', 'CON_GRUPO')
    """)
    op.execute("DELETE FROM public.md_menu WHERE codigo IN ('CON_CFG', 'CON_MAE')")
    op.execute("DELETE FROM public.md_menu WHERE codigo = 'CON'")
    op.execute("""
        DELETE FROM public.md_empresaxmodulo WHERE id_modulo IN (SELECT id_modulo FROM public.md_modulo WHERE codigo = 'CON')
    """)
    op.execute("DELETE FROM public.md_modulo WHERE codigo = 'CON'")

    op.execute("DROP TABLE public.m_confcontable")
    op.execute("DROP TABLE public.m_grupocontable")
    op.execute("DROP TABLE public.m_tipocomprobante")
    op.execute("DROP TABLE public.m_centrocosto")
    op.execute("DROP TABLE public.m_cuentacontable")
    op.execute("DROP TABLE public.m_rubro")
    op.execute("DROP TABLE public.m_auxiliarcontable")
