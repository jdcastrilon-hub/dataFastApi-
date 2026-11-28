from sqlalchemy import text
from sqlalchemy.orm import Session
from typing import Optional


def siguiente_numerador(db: Session, id_emp: int, codigo: str, prefijo_inicial: str = "", longitud_inicial: int = 6) -> Optional[int]:
    """
    Devuelve el siguiente consecutivo para (id_emp, codigo), creando la fila la
    primera vez que se pide ese numerador para esa empresa.

    Si "requiere_consecutivo" está en False para esa empresa/tipo, no incrementa
    y devuelve None: el módulo que llama debe permitir entonces que el usuario
    ingrese el código manualmente.

    El incremento (UPDATE ... RETURNING) confirma su propio commit de inmediato,
    para no dejar la fila bloqueada mientras dure la transacción de quien llama
    (igual que se comportan las secuencias nativas de Postgres que ya usa el
    sistema en otros módulos): si la operación que pidió el número falla después,
    el consecutivo queda con un salto, pero nunca se repite ni bloquea a otro usuario.
    """
    # 1. Aseguramos que la fila exista (primera vez que se pide este numerador para la empresa).
    #    El prefijo y la longitud iniciales solo se usan al crear la fila; despues manda lo guardado.
    db.execute(text("""
        INSERT INTO md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo, prefijo, longitud)
        VALUES (:id_emp, :codigo, 0, true, :prefijo, :longitud)
        ON CONFLICT (id_emp, codigo) DO NOTHING
    """), {"id_emp": id_emp, "codigo": codigo, "prefijo": prefijo_inicial, "longitud": longitud_inicial})
    db.commit()

    # 2. Verificamos si esta empresa/tipo debe respetar el consecutivo
    requiere = db.execute(text("""
        SELECT requiere_consecutivo FROM md_numeradores
        WHERE id_emp = :id_emp AND codigo = :codigo
    """), {"id_emp": id_emp, "codigo": codigo}).scalar()

    if not requiere:
        return None

    # 3. Incremento atómico: el UPDATE toma el bloqueo de fila solo por esta instrucción
    nuevo_valor = db.execute(text("""
        UPDATE md_numeradores
        SET ultimo_valor = ultimo_valor + 1
        WHERE id_emp = :id_emp AND codigo = :codigo
        RETURNING ultimo_valor
    """), {"id_emp": id_emp, "codigo": codigo}).scalar()
    db.commit()

    return nuevo_valor


def siguiente_numerador_en_transaccion(db: Session, id_emp: int, codigo: str) -> int:
    """
    Igual que siguiente_numerador, pero SIN commit: el numero se toma dentro de la transaccion de quien llama.
    Si el guardado falla despues, todo se deshace (tambien el numero) y el consecutivo NO queda con saltos.
    A cambio, la fila del numerador queda bloqueada hasta el commit/rollback: dos guardados simultaneos del
    mismo tipo se hacen cola (la transaccion es corta). Pensado para los comprobantes contables, cuyo
    consecutivo no puede tener saltos. Ignora "requiere_consecutivo": aqui el numero siempre es automatico.
    """
    db.execute(text("""
        INSERT INTO md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo, prefijo, longitud)
        VALUES (:id_emp, :codigo, 0, true, '', 6)
        ON CONFLICT (id_emp, codigo) DO NOTHING
    """), {"id_emp": id_emp, "codigo": codigo})
    return db.execute(text("""
        UPDATE md_numeradores SET ultimo_valor = ultimo_valor + 1
        WHERE id_emp = :id_emp AND codigo = :codigo
        RETURNING ultimo_valor
    """), {"id_emp": id_emp, "codigo": codigo}).scalar()


def previsualizar_numerador(db: Session, id_emp: int, codigo: str) -> Optional[int]:
    """
    Muestra cual seria el siguiente consecutivo para (id_emp, codigo) SIN
    consumirlo (a diferencia de siguiente_numerador, no hace INSERT ni UPDATE,
    solo lee) - pensado para pantallas que quieren mostrar el numero tentativo
    de un documento antes de grabar (ej. factura directa).

    Es un valor tentativo: si otra operacion consume el numerador entre esta
    lectura y el guardado real, el numero final puede terminar siendo distinto
    (mismo comportamiento que ya existia antes con el preview via pg_sequences).

    Si el numerador todavia no tiene fila (nunca se uso para esta empresa),
    devuelve 1 sin crear la fila - la fila recien se crea en siguiente_numerador,
    al momento de guardar de verdad.

    Si "requiere_consecutivo" esta en False, devuelve None (igual que
    siguiente_numerador): el formulario debe permitir ingreso manual, no hay
    nada que previsualizar.
    """
    fila = db.execute(text("""
        SELECT ultimo_valor, requiere_consecutivo FROM md_numeradores
        WHERE id_emp = :id_emp AND codigo = :codigo
    """), {"id_emp": id_emp, "codigo": codigo}).first()

    if fila is None:
        return 1

    ultimo_valor, requiere_consecutivo = fila
    if not requiere_consecutivo:
        return None

    return ultimo_valor + 1


def formatear_numerador(valor: int, longitud: int = 6) -> str:
    """Aplica el padding de ceros, ej. 123 -> '000123'."""
    return str(valor).zfill(longitud)


# --- Numeradores con prefijo y longitud configurables --------------------------------
# md_numeradores.prefijo / longitud: el formato lo elige la empresa (por defecto el que pasa quien llama).
# Hoy lo usa el codigo de los articulos de servicio.
CODIGO_NUMERADOR_SERVICIO = "SERVICIO"
PREFIJO_SERVICIO_DEFECTO = "SRV-"
LONGITUD_SERVICIO_DEFECTO = 4


def obtener_formato(db: Session, id_emp: int, codigo: str, prefijo_defecto: str, longitud_defecto: int) -> tuple[str, int]:
    """(prefijo, longitud) guardados para (id_emp, codigo); sin fila devuelve los valores por defecto."""
    fila = db.execute(text("""
        SELECT prefijo, longitud FROM md_numeradores WHERE id_emp = :id_emp AND codigo = :codigo
    """), {"id_emp": id_emp, "codigo": codigo}).first()
    if fila is None:
        return prefijo_defecto, longitud_defecto
    return fila.prefijo, fila.longitud


def guardar_formato(db: Session, id_emp: int, codigo: str, prefijo: str, longitud: int) -> None:
    """Fija el prefijo y la longitud de un numerador, creando la fila si todavia no existe.
    No confirma: lo hace quien llama, junto con el resto de lo que guarda."""
    db.execute(text("""
        INSERT INTO md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo, prefijo, longitud)
        VALUES (:id_emp, :codigo, 0, true, :prefijo, :longitud)
        ON CONFLICT (id_emp, codigo) DO UPDATE SET prefijo = EXCLUDED.prefijo, longitud = EXCLUDED.longitud
    """), {"id_emp": id_emp, "codigo": codigo, "prefijo": prefijo, "longitud": longitud})


def siguiente_codigo(db: Session, id_emp: int, codigo: str, prefijo_defecto: str, longitud_defecto: int) -> Optional[str]:
    """Siguiente consecutivo ya formateado con el prefijo y la longitud de la empresa (ej. 'SRV-0001').
    None si la empresa tiene "requiere_consecutivo" apagado: el codigo se digita a mano."""
    valor = siguiente_numerador(db, id_emp, codigo, prefijo_defecto, longitud_defecto)
    if valor is None:
        return None
    prefijo, longitud = obtener_formato(db, id_emp, codigo, prefijo_defecto, longitud_defecto)
    return prefijo + formatear_numerador(valor, longitud)


# --- Codigo unico de documento (idempotencia ante doble envio) ---------------------
# Contador GLOBAL por empresa (no por documento) que se emite al ENTRAR a la pantalla de
# venta / POS / nota credito. No es el numero de factura (ese sale de la resolucion y no
# tiene huecos): este puede tenerlos, porque abrir la pantalla y no vender gasta uno.
CODIGO_UNICO = "CODIGO_UNICO"


def siguiente_codigo_unico(db: Session, id_emp: int) -> int:
    """Emite el siguiente codigo unico de la empresa (con su propio commit, igual que
    siguiente_numerador: no deja bloqueada la fila mientras el usuario arma la venta)."""
    valor = siguiente_numerador(db, id_emp, CODIGO_UNICO)
    if valor is None:
        raise RuntimeError("El numerador CODIGO_UNICO no puede tener 'requiere_consecutivo' en falso.")
    return valor


def validar_y_bloquear_codigo_unico(db: Session, id_emp: int, codigo: Optional[int]) -> None:
    """Prepara el guardado idempotente de un documento. Debe llamarse DENTRO de la
    transaccion del documento, antes de buscar si ya existe uno con ese codigo:

    - exige un codigo que el servidor haya emitido (<= contador de la empresa); si no,
      un cliente podria inventar uno que luego choque con el que se emita de verdad;
    - toma un candado por (empresa, codigo) hasta el commit/rollback: dos peticiones
      simultaneas con el mismo codigo se serializan y la segunda ya ve el documento
      que creo la primera.
    """
    # Se importa aqui para no acoplar este modulo (usado por todos) con FastAPI al cargarlo
    from fastapi import HTTPException

    if codigo is None:
        raise HTTPException(
            status_code=400,
            detail="Falta el código único del documento. Recarga la pantalla e intenta de nuevo.")

    ultimo = db.execute(text("""
        SELECT ultimo_valor FROM md_numeradores WHERE id_emp = :id_emp AND codigo = :codigo
    """), {"id_emp": id_emp, "codigo": CODIGO_UNICO}).scalar()
    if ultimo is None or codigo < 1 or codigo > ultimo:
        raise HTTPException(
            status_code=400,
            detail="El código único del documento no es válido. Recarga la pantalla e intenta de nuevo.")

    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:clave, 0))"),
        {"clave": f"codigo_unico:{id_emp}:{codigo}"})
