"""stock: m_bodegas.principal pasa de texto 'SI'/'NO' a boolean

Revision ID: f4b8d2a6c139
Revises: b3d8f1a6c924
Create Date: 2026-11-28 00:00:00.000000

Defecto que lo destapo: el formulario guardaba 'SI'/'NO' pero al abrir comparaba contra 'S', asi que una bodega
principal se veia desmarcada y al guardar perdia la marca. La columna era varchar(2) sin restriccion de valores
(el esquema aceptaba cualquier texto), a diferencia de `activo` y del resto del sistema.

Dependencias de la columna (revisadas en la base antes del cambio):
- indice unico parcial ux_bodega_principal_por_sucursal: su WHERE compara con 'SI'; se recrea con `principal`
  (mismo nombre: app/exception_handlers.py traduce su violacion a un mensaje amigable);
- sp_core_nuevaempresa: inserta la bodega inicial con 'SI' -> true;
- reporte_inventarioxbodega: filtraba principal='S' (nunca coincidia) -> principal.
No hay vistas ni otros triggers que la lean. tiene_ubicaciones ('S'/'N') no se toca en esta entrega.

Las dos rutinas NO se reescriben con una copia del texto: se reemplaza SOLO el fragmento que usa la columna
sobre la definicion que haya en la base al aplicar (sp_core_nuevaempresa se edita tambien en vivo; copiar el
texto completo pisaria esos cambios). Si el fragmento no aparece exactamente una vez, la migracion se aborta.
Si la columna tuviera un valor distinto de SI/S/NO/N tambien se aborta sin tocar nada.
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'f4b8d2a6c139'
down_revision = 'b3d8f1a6c924'
branch_labels = None
depends_on = None


_ALTA_TEXTO = "'01', 'Bodega Principal', 'SI', 'N'"
_ALTA_BOOL = "'01', 'Bodega Principal', true, 'N'"
_REPORTE_TEXTO = "from m_bodegas where principal='S';"
_REPORTE_BOOL = "from m_bodegas where principal;"


def _reemplazar_en_rutina(nombre: str, antes: str, despues: str) -> None:
    """Cambia un unico fragmento de la definicion vigente de la rutina y la vuelve a crear."""
    comillas = lambda t: "'" + t.replace("'", "''") + "'"
    op.execute(f"""
        DO $migracion$
        DECLARE
            v_def text := pg_get_functiondef('public.{nombre}'::regproc);
            v_antes text := {comillas(antes)};
        BEGIN
            IF (length(v_def) - length(replace(v_def, v_antes, ''))) / length(v_antes) <> 1 THEN
                RAISE EXCEPTION 'La rutina {nombre} no contiene exactamente una vez el fragmento esperado: revisarla';
            END IF;
            EXECUTE replace(v_def, v_antes, {comillas(despues)});
        END
        $migracion$
    """)


def upgrade() -> None:
    op.execute("""
        DO $migracion$
        BEGIN
            IF EXISTS (SELECT 1 FROM public.m_bodegas WHERE upper(trim(principal)) NOT IN ('SI', 'S', 'NO', 'N')) THEN
                RAISE EXCEPTION 'm_bodegas.principal tiene valores distintos de SI/NO: revisarlos antes de migrar';
            END IF;
        END
        $migracion$
    """)
    op.execute("DROP INDEX public.ux_bodega_principal_por_sucursal")
    op.execute("ALTER TABLE public.m_bodegas ALTER COLUMN principal TYPE boolean USING (upper(trim(principal)) IN ('SI', 'S'))")
    op.execute("ALTER TABLE public.m_bodegas ALTER COLUMN principal SET DEFAULT false")
    op.execute("CREATE UNIQUE INDEX ux_bodega_principal_por_sucursal ON public.m_bodegas (id_sucursal) WHERE principal AND activo")
    op.execute("COMMENT ON COLUMN public.m_bodegas.principal IS 'true: bodega principal de la sucursal (aparece primera en las listas). Solo puede haber una activa por sucursal (indice ux_bodega_principal_por_sucursal).'")
    _reemplazar_en_rutina("sp_core_nuevaempresa", _ALTA_TEXTO, _ALTA_BOOL)
    _reemplazar_en_rutina("reporte_inventarioxbodega", _REPORTE_TEXTO, _REPORTE_BOOL)


def downgrade() -> None:
    op.execute("DROP INDEX public.ux_bodega_principal_por_sucursal")
    op.execute("ALTER TABLE public.m_bodegas ALTER COLUMN principal DROP DEFAULT")
    op.execute("ALTER TABLE public.m_bodegas ALTER COLUMN principal TYPE character varying(2) USING (CASE WHEN principal THEN 'SI' ELSE 'NO' END)")
    op.execute("CREATE UNIQUE INDEX ux_bodega_principal_por_sucursal ON public.m_bodegas (id_sucursal) WHERE ((principal)::text = 'SI'::text) AND (activo = true)")
    op.execute("COMMENT ON COLUMN public.m_bodegas.principal IS 'SI o NO: marca la bodega por defecto (aparece primero en las listas de selección). No hay restricción de una sola principal.'")
    _reemplazar_en_rutina("sp_core_nuevaempresa", _ALTA_BOOL, _ALTA_TEXTO)
    _reemplazar_en_rutina("reporte_inventarioxbodega", _REPORTE_BOOL, _REPORTE_TEXTO)
