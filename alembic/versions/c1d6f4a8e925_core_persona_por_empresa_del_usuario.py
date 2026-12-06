"""core: la persona del usuario pasa a ser por empresa (md_empresaxuser.id_persona)

Revision ID: c1d6f4a8e925
Revises: b9d5e3a7f241
Create Date: 2026-12-01 00:00:00.000000

Spec: docs/tecnica/specs/core/seguridad-administracion.md (paso 2)

Hasta ahora la persona de un usuario colgaba de la cuenta (md_usuarios.id_persona) y era de UNA sola
empresa, aunque la cuenta tuviera acceso a varias. Cada empresa lleva su propio directorio de personas, asi
que desde la segunda empresa esa persona era ajena (no se podia editar ni usar, y se veia entre empresas).

- md_empresaxuser.id_persona: la persona del usuario EN esa empresa, con llave compuesta (id_emp, id_persona)
  hacia m_personas, igual que clientes y proveedores.
- Relleno: la persona propia de la cuenta si ya es de esa empresa; si no, la que la empresa ya tenga con el
  mismo documento; si no, una copia de la persona de la cuenta (las copias son personas nuevas de esa empresa).
- md_usuarios.id_persona NO se toca: queda como la persona de origen de la cuenta (la que sirve para validar el
  documento al asociar el usuario a otra empresa). Su retiro, si procede, es otro cambio.

Downgrade: quita la llave y la columna. Las personas copiadas durante el relleno son datos validos de su
empresa y se conservan.
"""
from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision = 'c1d6f4a8e925'
down_revision = 'b9d5e3a7f241'
branch_labels = None
depends_on = None

_COLUMNAS_PERSONA = ("id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, sexo, fec_nacimiento, direccion, "
                     "telefono, mail, id_ciudad, tipo_persona, logs")


def aplicar(conn) -> None:
    """Cuerpo de la migracion sobre una conexion (separado para poder probarlo dentro de una transaccion que se descarta)."""
    conn.execute(text("ALTER TABLE public.md_empresaxuser ADD COLUMN id_persona integer"))

    # 1. La persona de la cuenta ya es de esa empresa
    conn.execute(text("""
        UPDATE public.md_empresaxuser e SET id_persona = u.id_persona
        FROM public.md_usuarios u
        JOIN public.m_personas p ON p.id_persona = u.id_persona
        WHERE e.id_usuario = u.id_usuario AND p.id_emp = e.id_emp"""))

    # 2 y 3. La empresa ya tiene esa persona (mismo documento) o se le copia
    pendientes = conn.execute(text("""
        SELECT e.id_usuario, e.id_emp, u.id_persona
        FROM public.md_empresaxuser e JOIN public.md_usuarios u ON u.id_usuario = e.id_usuario
        WHERE e.id_persona IS NULL ORDER BY e.id_usuario, e.id_emp""")).all()
    for id_usuario, id_emp, id_origen in pendientes:
        id_persona = conn.execute(text("""
            SELECT p2.id_persona FROM public.m_personas p2
            WHERE p2.id_emp = :e AND p2.cod_tit = (SELECT cod_tit FROM public.m_personas WHERE id_persona = :o)"""),
            {"e": id_emp, "o": id_origen}).scalar()
        if id_persona is None:
            id_persona = conn.execute(text(f"""
                INSERT INTO public.m_personas (id_emp, {_COLUMNAS_PERSONA}, fecha_mod)
                SELECT :e, {_COLUMNAS_PERSONA}, now() FROM public.m_personas WHERE id_persona = :o
                RETURNING id_persona"""), {"e": id_emp, "o": id_origen}).scalar()
        conn.execute(text("""
            UPDATE public.md_empresaxuser SET id_persona = :p WHERE id_usuario = :u AND id_emp = :e"""),
            {"p": id_persona, "u": id_usuario, "e": id_emp})

    conn.execute(text("""
        ALTER TABLE public.md_empresaxuser
        ADD CONSTRAINT fk_empresaxuser_persona_emp
        FOREIGN KEY (id_emp, id_persona) REFERENCES public.m_personas (id_emp, id_persona)"""))
    conn.execute(text("ALTER TABLE public.md_empresaxuser ALTER COLUMN id_persona SET NOT NULL"))


def upgrade() -> None:
    aplicar(op.get_bind())


def downgrade() -> None:
    op.execute("ALTER TABLE public.md_empresaxuser DROP CONSTRAINT fk_empresaxuser_persona_emp")
    op.execute("ALTER TABLE public.md_empresaxuser DROP COLUMN id_persona")
