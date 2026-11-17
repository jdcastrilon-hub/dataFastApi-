"""Arma el documento electronico canonico de una venta leyendo la BD (solo lectura, sin red).

Si falta algun dato o codigo DIAN que el proveedor exige, NO devuelve documento: devuelve la lista de
faltantes en lenguaje del usuario (el monitor la muestra y la factura queda en ERROR_DATOS hasta que se
corrija el maestro). El constructor es independiente del proveedor: los codigos son los DIAN que
guardan los maestros en `cod_dian`.
"""
import re
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import repository_facturacionelectronica
from .documento_electronico import (
    FORMA_PAGO_CONTADO, FORMA_PAGO_CREDITO, ClienteDE, DocumentoElectronico, ImpuestoDE, ItemDE, PagoDE,
    ResultadoConstruccion)

CODIGO_ESTANDAR_PRODUCTO = "999"      # adopcion del contribuyente (GTIN de m_artxcodigobarra: opcion futura)
TOPE_REDONDEO = Decimal("500.00")     # el proveedor acepta un ajuste de hasta +-500 entre pagos y total
DOCUMENTO_CREDITO = "Credito"         # t_facturas.documento de las ventas a credito
TIPO_DOCUMENTO_NIT = "31"
PAIS_POR_DEFECTO = "CO"

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class _Faltantes:
    """Junta los mensajes sin repetirlos: un mismo problema en 40 lineas se informa una sola vez
    con unos ejemplos."""

    def __init__(self) -> None:
        self._mensajes: Dict[str, List[str]] = {}

    def agregar(self, mensaje: str, articulo: Optional[str] = None) -> None:
        referencias = self._mensajes.setdefault(mensaje, [])
        if articulo and articulo not in referencias:
            referencias.append(articulo)

    def hay(self) -> bool:
        return bool(self._mensajes)

    def mensajes(self) -> List[str]:
        resultado = []
        for mensaje, articulos in self._mensajes.items():
            if articulos:
                ejemplos = ", ".join(articulos[:3])
                resto = f" y {len(articulos) - 3} más" if len(articulos) > 3 else ""
                mensaje = f"{mensaje} (artículos: {ejemplos}{resto})"
            resultado.append(mensaje)
        return resultado


def _limpiar(valor: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (valor or "").strip())


def _identificacion(cod_tit: Optional[str], tipo_documento: Optional[str]) -> str:
    """Numero sin digito de verificacion ni guion ni puntos (el proveedor calcula el DV)."""
    valor = _limpiar(cod_tit).replace(" ", "").replace(".", "")
    if "-" in valor:
        valor = valor.split("-")[0] if tipo_documento == TIPO_DOCUMENTO_NIT else valor.replace("-", "")
    return valor


def _cliente(db: Session, id_emp: int, id_cliente: int, faltantes: _Faltantes) -> Optional[ClienteDE]:
    fila = db.execute(text("""
        SELECT p.cod_tit, p.nombres, p.apellidos, p.nombre_completo, p.tipo_persona, p.direccion, p.telefono,
               p.mail, td.cod_tipodoc, td.cod_dian AS tipodoc_dian, ci.cod_ciudad, pa.cod_dian AS pais_dian
        FROM m_clientes c
        JOIN m_personas p ON p.id_persona = c.id_persona AND p.id_emp = c.id_emp
        JOIN m_tipodocumentos td ON td.id = p.id_tipodoc
        LEFT JOIN m_ciudades ci ON ci.id_ciudad = p.id_ciudad
        LEFT JOIN m_departamentos d ON d.id_departamento = ci.id_departamento
        LEFT JOIN m_pais pa ON pa.id_pais = d.id_pais
        WHERE c.id_emp = :id_emp AND c.id_cliente = :id_cliente
    """), {"id_emp": id_emp, "id_cliente": id_cliente}).mappings().first()
    if fila is None:
        faltantes.agregar("El cliente de la factura no existe.")
        return None

    if not fila["tipodoc_dian"]:
        faltantes.agregar(f"El tipo de documento '{fila['cod_tipodoc']}' del cliente no tiene código DIAN.")
    identificacion = _identificacion(fila["cod_tit"], fila["tipodoc_dian"])
    if not identificacion:
        faltantes.agregar("El cliente no tiene número de identificación.")

    juridica = fila["tipo_persona"] == "J"
    razon_social = nombres = None
    if juridica:
        razon_social = _limpiar(fila["nombres"]) or _limpiar(fila["nombre_completo"])
        if not razon_social:
            faltantes.agregar("El cliente (persona jurídica) no tiene razón social.")
    else:
        nombres = _limpiar(f"{fila['nombres'] or ''} {fila['apellidos'] or ''}") or _limpiar(fila["nombre_completo"])
        if not nombres:
            faltantes.agregar("El cliente no tiene nombre.")

    responsabilidades = [r[0] for r in db.execute(text(
        "SELECT cod_dian FROM m_clientes_responsabilidad WHERE id_cliente = :id ORDER BY cod_dian"),
        {"id": id_cliente}).fetchall()]
    email = _limpiar(fila["mail"])
    return ClienteDE(
        tipo_documento=fila["tipodoc_dian"] or "",
        identificacion=identificacion,
        persona_juridica=juridica,
        razon_social=razon_social,
        nombres=nombres,
        direccion=_limpiar(fila["direccion"]) or None,
        telefono=_limpiar(fila["telefono"]) or None,
        email=email if _EMAIL.match(email) else None,
        pais=fila["pais_dian"] or PAIS_POR_DEFECTO,
        municipio=fila["cod_ciudad"] or None,
        responsabilidades=responsabilidades)


def _items(db: Session, id_emp: int, id_trans: int, faltantes: _Faltantes) -> List[ItemDE]:
    filas = db.execute(text("""
        SELECT d.linea, a.cod_articulo, a.nom_articulo, d.cantidad, d.precio_unit, d.porc_dcto, d.referencia,
               u.cod_unidad, u.cod_dian AS unidad_dian,
               i.id AS id_impuesto, i.nombre_tasa, i.porc_tasa, i.es_excluido, ti.cod_dian AS impuesto_dian
        FROM td_facturas d
        JOIN m_articulos a ON a.id_articulo = d.id_articulo
        JOIN m_unidades u ON u.id = a.id_unidad
        LEFT JOIN m_impuesto i ON i.id = d.id_tasaimp1
        LEFT JOIN m_tipoimpuesto ti ON ti.id = i.id_tipo
        WHERE d.id_emp = :id_emp AND d.id_trans = :id_trans
        ORDER BY d.linea
    """), {"id_emp": id_emp, "id_trans": id_trans}).mappings().all()
    if not filas:
        faltantes.agregar("La factura no tiene líneas.")

    items = []
    for f in filas:
        articulo = f["cod_articulo"]
        if not f["unidad_dian"]:
            faltantes.agregar(f"La unidad de medida '{f['cod_unidad']}' no tiene código DIAN", articulo)
        if Decimal(f["precio_unit"]) <= 0:
            # El proveedor/DIAN no aceptan una linea sin valor (precio minimo 0.01): se avisa antes de enviar.
            faltantes.agregar("La línea tiene precio 0: la factura electrónica no admite líneas sin valor "
                              "(corrige el precio del artículo o de la lista de precios)", articulo)
        if f["id_impuesto"] is None:
            faltantes.agregar("Hay líneas sin impuesto", articulo)
        elif not f["impuesto_dian"]:
            faltantes.agregar(f"El impuesto '{f['nombre_tasa']}' no tiene tipo de impuesto con código DIAN", articulo)
        impuestos = []
        if f["id_impuesto"] is not None and f["impuesto_dian"]:
            impuestos.append(ImpuestoDE(
                codigo=f["impuesto_dian"], tasa=Decimal(f["porc_tasa"]), excluido=bool(f["es_excluido"])))
        items.append(ItemDE(
            codigo=articulo, nombre=_limpiar(f["nom_articulo"]), cantidad=Decimal(f["cantidad"]),
            precio_unitario=Decimal(f["precio_unit"]), descuento_porcentaje=Decimal(f["porc_dcto"]),
            unidad=f["unidad_dian"] or "", impuestos=impuestos,
            # `referencia` suele repetir el nombre del articulo: solo es nota si agrega algo
            nota=nota if (nota := _limpiar(f["referencia"])) and nota.lower() != _limpiar(f["nom_articulo"]).lower() else None))
    return items


_CENTAVO = Decimal("0.01")


def _r2(valor: Decimal) -> Decimal:
    """Redondeo a 2 decimales «mitad al par» (1761.905 -> 1761.90): el que se observa en el proveedor con dos facturas reales; si alguna vez difiere, el envio corrige con el total que el propio proveedor informa (ver emision._corregir_redondeo)."""
    return valor.quantize(_CENTAVO, rounding=ROUND_HALF_EVEN)


def total_calculado_por_el_proveedor(items: List[ItemDE]) -> Decimal:
    """El total que el proveedor calcula con lo que le enviamos, linea por linea: valor bruto = cantidad x precio neto,
    descuento = bruto x %, base = bruto - descuento, impuesto = base x tarifa, cada paso redondeado a 2 decimales.
    Puede diferir en centavos del total de Nekoor (que calcula con el precio neto SIN redondear cuando la lista de
    precios incluye IVA): esa diferencia es el `cash_rounding_amount` que hace cuadrar los medios de pago."""
    total = Decimal("0")
    for it in items:
        bruto = _r2(it.cantidad * it.precio_unitario)
        base = bruto - _r2(bruto * it.descuento_porcentaje / 100)
        impuesto = sum((_r2(base * i.tasa / 100) for i in it.impuestos if not i.excluido), Decimal("0"))
        total += base + impuesto
    return total


def _pagos(db: Session, cab, forma_pago: str, faltantes: _Faltantes) -> List[PagoDE]:
    filas = db.execute(text("""
        SELECT m.importe, mp.tipo, mp.cod_dian
        FROM td_facturas_mediopago m
        JOIN m_mediopagos mp ON mp.id = m.id_mediopago
        WHERE m.id_emp = :id_emp AND m.id_trans = :id_trans
        ORDER BY m.linea
    """), {"id_emp": cab["id_emp"], "id_trans": cab["id_trans"]}).mappings().all()
    if not filas:
        faltantes.agregar("La factura no tiene medios de pago.")

    vencimiento = None
    if forma_pago == FORMA_PAGO_CREDITO:
        vencimiento = cab["fec_venc"]
        if vencimiento is None or vencimiento <= cab["fec_doc"]:
            faltantes.agregar("La factura a crédito no tiene una fecha de vencimiento posterior a la fecha de emisión.")

    pagos = []
    for f in filas:
        if not f["cod_dian"]:
            faltantes.agregar(f"El medio de pago '{f['tipo']}' no tiene código DIAN.")
        pagos.append(PagoDE(
            forma=forma_pago, medio=f["cod_dian"] or "", importe=Decimal(f["importe"]), vencimiento=vencimiento))
    return pagos


def construir_documento(db: Session, id_emp: int, id_trans: int) -> ResultadoConstruccion:
    """Arma el documento canonico de la venta `id_trans`. Solo lee. Ver la nota del modulo."""
    faltantes = _Faltantes()
    cab = db.execute(text("""
        SELECT f.id_emp, f.id_trans, f.id_cliente, f.fec_doc, f.fec_venc, f.documento, f.observacion, f.codigo_unico,
               f.imp_neto, f.imp_descuento, f.valor_impuesto1, f.imp_total, r.id_externo
        FROM t_facturas f
        LEFT JOIN m_resoluciones r ON r.id = f.id_resolucion
        WHERE f.id_emp = :id_emp AND f.id_trans = :id_trans
    """), {"id_emp": id_emp, "id_trans": id_trans}).mappings().first()
    if cab is None:
        return ResultadoConstruccion(faltantes=["La factura no existe."])

    forma_pago = FORMA_PAGO_CREDITO if cab["documento"] == DOCUMENTO_CREDITO else FORMA_PAGO_CONTADO
    cliente = _cliente(db, id_emp, cab["id_cliente"], faltantes)
    items = _items(db, id_emp, id_trans, faltantes)
    pagos = _pagos(db, cab, forma_pago, faltantes)

    # El proveedor valida que los medios de pago sumen su PROPIO total (items ya redondeados a 2 decimales), que puede
    # diferir en centavos del de Nekoor: la diferencia viaja como ajuste de redondeo (`cash_rounding_amount`).
    redondeo = sum((p.importe for p in pagos), Decimal("0")) - total_calculado_por_el_proveedor(items)
    if abs(redondeo) > TOPE_REDONDEO:
        faltantes.agregar(f"Los medios de pago no cuadran con el total de la factura (diferencia de {redondeo}).")

    if faltantes.hay() or cliente is None:
        return ResultadoConstruccion(faltantes=faltantes.mensajes())

    conf = repository_facturacionelectronica.get_conf(db, id_emp)
    enviar_email = bool(conf.enviar_email) if conf is not None else True
    return ResultadoConstruccion(documento=DocumentoElectronico(
        id_emp=id_emp,
        id_trans=id_trans,
        referencia=repository_facturacionelectronica.referencia_de(id_emp, id_trans, cab["codigo_unico"]),
        fecha_venta=cab["fec_doc"],
        observacion=_limpiar(cab["observacion"])[:250] or None,
        forma_pago=forma_pago,
        cliente=cliente,
        items=items,
        pagos=pagos,
        redondeo=redondeo,
        # Sin correo valido no se puede enviar (el consumidor final normalmente no tiene)
        enviar_email=enviar_email and cliente.email is not None,
        id_externo_rango=cab["id_externo"],
        total_neto=Decimal(cab["imp_neto"]),
        total_descuento=Decimal(cab["imp_descuento"]),
        total_impuestos=Decimal(cab["valor_impuesto1"]),
        total=Decimal(cab["imp_total"])))
