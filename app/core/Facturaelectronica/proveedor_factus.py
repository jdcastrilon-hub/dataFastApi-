"""Adaptador de Factus (https://developers.factus.com.co).

Traduce el documento canonico a `POST /v2/bills/validate` y normaliza la respuesta. Solo CLASIFICA los
errores (ver proveedor_base); no reintenta ni decide estados. Nunca escribe credenciales, tokens ni el
cuerpo de las peticiones en los registros.
"""
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional

import httpx

from .documento_electronico import DocumentoElectronico
from .proveedor_base import (
    ConexionProveedor, ErrorConflicto, ErrorCredenciales, ErrorDatos, ErrorPaquete, ErrorProveedor,
    ErrorTransitorio, EstadoCuenta, ProveedorFE, RangoProveedor, ResultadoEmision)

log = logging.getLogger("facturaelectronica.factus")

DOCUMENTO_FACTURA = "01"
OPERACION_ESTANDAR = "10"
CODIGO_ESTANDAR_PRODUCTO = "999"
MARGEN_TOKEN_SEG = 60                  # se renueva un minuto antes de que venza


# ------------------------------------------------------------------------------ token / http
@dataclass
class _Token:
    acceso: str
    refresco: Optional[str]
    vence: float                       # time.monotonic()
    expira_en: int                     # segundos informados por el proveedor


_TOKENS: Dict[str, _Token] = {}
_LOCKS: Dict[str, threading.Lock] = {}
_LOCKS_GUARDA = threading.Lock()
_CLIENTE: Optional[httpx.Client] = None
_CLIENTE_GUARDA = threading.Lock()


def _lock_de(clave: str) -> threading.Lock:
    with _LOCKS_GUARDA:
        return _LOCKS.setdefault(clave, threading.Lock())


def _cliente() -> httpx.Client:
    """Un cliente compartido: reutiliza conexiones (menos latencia) y es seguro entre hilos."""
    global _CLIENTE
    with _CLIENTE_GUARDA:
        if _CLIENTE is None:
            _CLIENTE = httpx.Client(limits=httpx.Limits(max_connections=20, max_keepalive_connections=10))
        return _CLIENTE


def _dos_decimales(valor: Decimal) -> str:
    return f"{Decimal(valor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


def _mensaje(resp: httpx.Response) -> str:
    """Texto util de un error del proveedor, sea cual sea la forma del cuerpo."""
    try:
        cuerpo = resp.json()
    except ValueError:
        return (resp.text or "")[:500] or f"HTTP {resp.status_code}"
    if isinstance(cuerpo, dict):
        partes = []
        principal = cuerpo.get("message") or cuerpo.get("error") or cuerpo.get("error_description")
        if principal:
            partes.append(str(principal))
        errores = cuerpo.get("errors")
        if errores is None and isinstance(cuerpo.get("data"), dict):
            errores = cuerpo["data"].get("errors")
        if isinstance(errores, dict):
            partes.extend(f"{campo}: {'; '.join(map(str, valor)) if isinstance(valor, list) else valor}"
                          for campo, valor in errores.items())
        elif isinstance(errores, list):
            partes.extend(map(str, errores))
        if partes:
            return " | ".join(partes)[:800]
    return str(cuerpo)[:500]


def _cuerpo_json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return {"texto": (resp.text or "")[:1000]}


class ProveedorFactus(ProveedorFE):
    codigo = "FACTUS"
    asigna_numero_fiscal = True

    # ----------------------------------------------------------------------- bajo nivel
    def _enviar(self, cx: ConexionProveedor, metodo: str, ruta: str, *, token: Optional[str] = None,
                json: Any = None, data: Optional[dict] = None, params: Optional[dict] = None,
                timeout_lectura: Optional[float] = None, emite: bool = False) -> httpx.Response:
        cabeceras = {"Accept": "application/json"}
        if token:
            cabeceras["Authorization"] = f"Bearer {token}"
        tiempos = httpx.Timeout(connect=cx.timeout_conexion, read=timeout_lectura or cx.timeout_lectura,
                                write=10.0, pool=5.0)
        inicio = time.monotonic()
        try:
            resp = _cliente().request(metodo, cx.url_base.rstrip("/") + ruta, headers=cabeceras, json=json,
                                      data=data, params=params, timeout=tiempos)
        except (httpx.ConnectTimeout, httpx.ConnectError) as e:
            raise ErrorTransitorio(f"No se pudo conectar con el proveedor ({type(e).__name__}).")
        except httpx.TimeoutException as e:
            # Al emitir, un timeout de lectura no dice si el proveedor la proceso o no
            raise ErrorTransitorio(f"El proveedor no respondió a tiempo ({type(e).__name__}).", incierto=emite)
        except httpx.TransportError as e:
            raise ErrorTransitorio(f"Fallo de red con el proveedor ({type(e).__name__}).", incierto=emite)
        log.info("factus %s %s -> %s en %.2fs", metodo, ruta.split("?")[0], resp.status_code, time.monotonic() - inicio)
        return resp

    def _clasificar(self, resp: httpx.Response, emite: bool = False) -> httpx.Response:
        estado = resp.status_code
        if 200 <= estado < 300:
            return resp
        detalle, cuerpo = _mensaje(resp), _cuerpo_json(resp)
        if estado in (400, 422):
            raise ErrorDatos(detalle, estado, cuerpo)
        if estado in (401, 403):
            raise ErrorCredenciales(detalle, estado, cuerpo)
        if estado == 402:
            raise ErrorPaquete(detalle, estado, cuerpo)
        if estado == 409:
            raise ErrorConflicto(detalle, estado, cuerpo)
        if estado == 429 or estado >= 500:
            espera = resp.headers.get("Retry-After")
            raise ErrorTransitorio(detalle, estado, cuerpo, incierto=emite and estado >= 500,
                                   reintentar_en_seg=int(espera) if espera and espera.isdigit() else None)
        raise ErrorProveedor(detalle, estado, cuerpo)

    def _pedir_token(self, cx: ConexionProveedor, datos: dict) -> _Token:
        resp = self._enviar(cx, "POST", "/oauth/token", data=datos)
        if resp.status_code != 200:
            detalle = _mensaje(resp)
            if resp.status_code in (400, 401, 403, 422):
                raise ErrorCredenciales(f"No se pudo autenticar: {detalle}", resp.status_code, _cuerpo_json(resp))
            self._clasificar(resp)
        cuerpo = _cuerpo_json(resp)
        if not isinstance(cuerpo, dict) or not cuerpo.get("access_token"):
            raise ErrorProveedor("La respuesta de autenticación no trae access_token.", resp.status_code)
        expira_en = int(cuerpo.get("expires_in") or 3600)
        margen = MARGEN_TOKEN_SEG if expira_en > 2 * MARGEN_TOKEN_SEG else expira_en * 0.2
        return _Token(cuerpo["access_token"], cuerpo.get("refresh_token"), time.monotonic() + expira_en - margen, expira_en)

    def _iniciar_sesion(self, cx: ConexionProveedor) -> _Token:
        c = cx.credenciales
        return self._pedir_token(cx, {
            "grant_type": "password", "client_id": c["client_id"], "client_secret": c["client_secret"],
            "username": c["usuario"], "password": c["password"]})

    def _token(self, cx: ConexionProveedor, forzar: bool = False) -> _Token:
        with _lock_de(cx.clave_cuenta):
            actual = _TOKENS.get(cx.clave_cuenta)
            if actual and not forzar and time.monotonic() < actual.vence:
                return actual
            nuevo = None
            if actual and actual.refresco:
                try:
                    nuevo = self._pedir_token(cx, {
                        "grant_type": "refresh_token", "client_id": cx.credenciales["client_id"],
                        "client_secret": cx.credenciales["client_secret"], "refresh_token": actual.refresco})
                except ErrorCredenciales:
                    nuevo = None          # el refresh vencio o no sirve: se inicia sesion de nuevo
            _TOKENS[cx.clave_cuenta] = nuevo or self._iniciar_sesion(cx)
            return _TOKENS[cx.clave_cuenta]

    def _llamar(self, cx: ConexionProveedor, metodo: str, ruta: str, *, emite: bool = False,
                permitir_404: bool = False, **kw) -> Optional[httpx.Response]:
        """Llamada autenticada: si el token fue rechazado (401) lo renueva UNA vez y repite."""
        resp = self._enviar(cx, metodo, ruta, token=self._token(cx).acceso, emite=emite, **kw)
        if resp.status_code == 401:
            resp = self._enviar(cx, metodo, ruta, token=self._token(cx, forzar=True).acceso, emite=emite, **kw)
        if resp.status_code == 404 and permitir_404:
            return None
        return self._clasificar(resp, emite)

    def diagnostico_token(self, cx: ConexionProveedor) -> Dict[str, Any]:
        """Para la prueba de humo: cuanto dura el token y si trae refresh (nunca devuelve el token)."""
        token = self._token(cx, forzar=True)
        return {"expira_en_seg": token.expira_en, "tiene_refresh": bool(token.refresco)}

    # ------------------------------------------------------------------ traduccion y lectura
    def a_json(self, d: DocumentoElectronico) -> Dict[str, Any]:
        """Documento canonico -> cuerpo de POST /v2/bills/validate (factura estandar)."""
        c = d.cliente
        cliente: Dict[str, Any] = {
            "identification_document_code": c.tipo_documento,
            "identification": c.identificacion,
            "legal_organization_code": "1" if c.persona_juridica else "2",
        }
        cliente["company" if c.persona_juridica else "names"] = c.razon_social if c.persona_juridica else c.nombres
        for campo, valor in (("address", c.direccion), ("email", c.email), ("phone", c.telefono),
                             ("country_code", c.pais), ("municipality_code", c.municipio)):
            if valor:
                cliente[campo] = valor
        if c.responsabilidades:
            cliente["responsibilities"] = list(c.responsabilidades)

        items = []
        for it in d.items:
            impuestos = []
            for imp in it.impuestos:
                impuesto: Dict[str, Any] = {"code": imp.codigo, "rate": _dos_decimales(imp.tasa)}
                if imp.excluido:
                    impuesto["is_excluded"] = True
                impuestos.append(impuesto)
            item: Dict[str, Any] = {
                "code_reference": it.codigo, "name": it.nombre,
                "quantity": _dos_decimales(it.cantidad), "discount_rate": _dos_decimales(it.descuento_porcentaje),
                "price": _dos_decimales(it.precio_unitario), "unit_measure_code": it.unidad,
                "standard_code": CODIGO_ESTANDAR_PRODUCTO, "taxes": impuestos,
            }
            if it.nota:
                item["note"] = it.nota
            items.append(item)

        pagos = []
        for p in d.pagos:
            pago: Dict[str, Any] = {"payment_form": p.forma, "payment_method_code": p.medio,
                                    "amount": _dos_decimales(p.importe)}
            if p.vencimiento:
                pago["due_date"] = p.vencimiento.isoformat()
            pagos.append(pago)

        # Orden legible (tambien el que se guarda): cabecera, pagos, cliente y, al final, los items.
        cuerpo: Dict[str, Any] = {"reference_code": d.referencia, "document": DOCUMENTO_FACTURA}
        if d.id_externo_rango:
            cuerpo["numbering_range_id"] = int(d.id_externo_rango)
        cuerpo["operation_type"] = OPERACION_ESTANDAR
        if d.observacion:
            cuerpo["observation"] = d.observacion
        cuerpo["send_email"] = d.enviar_email
        cuerpo["payment_details"] = pagos
        cuerpo["cash_rounding_amount"] = _dos_decimales(d.redondeo)
        cuerpo["customer"] = cliente
        cuerpo["items"] = items
        return cuerpo

    @staticmethod
    def _fecha_validacion(texto: Optional[str]) -> Optional[datetime]:
        for formato in ("%d-%m-%Y %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(texto or "", formato)
            except ValueError:
                continue
        return None

    @staticmethod
    def _fecha_rango(texto: Optional[str]) -> Optional[date]:
        """Fechas del rango de numeracion: `19-01-2019` (dd-mm-aaaa) o ISO."""
        for formato in ("%d-%m-%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(texto or "", formato).date()
            except ValueError:
                continue
        return None

    @staticmethod
    def _entero(valor: Any) -> Optional[int]:
        try:
            return int(valor) if valor is not None and str(valor).strip() != "" else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _separar_numero(numero: Optional[str], prefijo: Optional[str]):
        """`SETP990002443` + prefijo `SETP` -> ('SETP', 990002443). Sin prefijo informado se separa por letras."""
        if not numero:
            return None, None
        if prefijo and numero.startswith(prefijo):
            resto = numero[len(prefijo):]
            return prefijo, int(resto) if resto.isdigit() else None
        m = re.match(r"^(\D*)(\d+)$", numero)
        return (m.group(1) or None, int(m.group(2))) if m else (None, None)

    def _resultado(self, cuerpo: Any, referencia: str, payload: Optional[dict] = None) -> ResultadoEmision:
        data = cuerpo.get("data") if isinstance(cuerpo, dict) else None
        data = data or {}
        if isinstance(data.get("bill"), dict):
            data = data["bill"]
        rango = data.get("numbering_range") if isinstance(data.get("numbering_range"), dict) else {}
        numero_texto = data.get("number")
        prefijo, numero = self._separar_numero(numero_texto, rango.get("prefix"))
        enlaces = data.get("links") if isinstance(data.get("links"), dict) else {}
        totales = data.get("totals") if isinstance(data.get("totals"), dict) else {}
        errores = data.get("errors")
        return ResultadoEmision(
            validada=bool(data.get("is_validated")), referencia=data.get("reference_code") or referencia,
            prefijo=prefijo, numero=numero, numero_texto=numero_texto, cufe=data.get("cufe"),
            qr_url=enlaces.get("qr"), public_url=enlaces.get("public_url"),
            validada_en=self._fecha_validacion(data.get("validated_at") or data.get("validated")),
            errores=errores if isinstance(errores, dict) else ({"avisos": errores} if errores else {}),
            total=Decimal(str(totales["total"])) if totales.get("total") is not None else None,
            resolucion_numero=str(rango["resolution_number"]) if rango.get("resolution_number") else None,
            resolucion_fecha=self._fecha_rango(rango.get("start_date")),
            resolucion_vigencia_hasta=self._fecha_rango(rango.get("end_date")),
            rango_desde=self._entero(rango.get("from")), rango_hasta=self._entero(rango.get("to")),
            payload=payload or {}, respuesta=cuerpo if isinstance(cuerpo, dict) else {"cuerpo": cuerpo})

    # ------------------------------------------------------------------------- contrato
    def emitir(self, cx: ConexionProveedor, documento: DocumentoElectronico,
               timeout_lectura: Optional[float] = None) -> ResultadoEmision:
        payload = self.a_json(documento)
        resp = self._llamar(cx, "POST", "/v2/bills/validate", json=payload, emite=True, timeout_lectura=timeout_lectura)
        return self._resultado(_cuerpo_json(resp), documento.referencia, payload)

    @staticmethod
    def _lista(cuerpo: Any) -> List[dict]:
        """El listado puede venir como {"data": [...]} o {"data": {"data": [...]}}."""
        data = cuerpo.get("data") if isinstance(cuerpo, dict) else cuerpo
        if isinstance(data, dict):
            data = data.get("data", [])
        return [x for x in (data or []) if isinstance(x, dict)]

    def consultar_por_referencia(self, cx: ConexionProveedor, referencia: str) -> Optional[ResultadoEmision]:
        resp = self._llamar(cx, "GET", "/v2/bills", params={"filter[reference_code]": referencia})
        filas = [f for f in self._lista(_cuerpo_json(resp)) if f.get("reference_code") in (None, referencia)]
        if not filas:
            return None
        fila = filas[0]
        validada = bool(fila.get("is_validated", fila.get("status") in (1, "1", True)))
        # El listado no trae CUFE, QR ni enlaces: de una factura validada se pide el detalle por su numero
        # (misma forma que la respuesta de crear)
        if validada and fila.get("number"):
            detalle = self._llamar(cx, "GET", f"/v2/bills/{fila['number']}", permitir_404=True)
            if detalle is not None:
                return self._resultado(_cuerpo_json(detalle), referencia)
        return self._resultado({"data": {**fila, "is_validated": validada}}, referencia)

    def eliminar_no_validada(self, cx: ConexionProveedor, referencia: str) -> bool:
        resp = self._llamar(cx, "DELETE", f"/v2/bills/destroy/reference/{referencia}", permitir_404=True)
        return resp is not None

    def listar_rangos(self, cx: ConexionProveedor) -> List[RangoProveedor]:
        resp = self._llamar(cx, "GET", "/v2/numbering-ranges", params={"filter[is_active]": 1})
        rangos = []
        for r in self._lista(_cuerpo_json(resp)):
            documento = str(r.get("document") or "")
            if "factura" not in documento.lower():
                continue
            rangos.append(RangoProveedor(
                id_externo=str(r.get("id")), documento=documento, prefijo=r.get("prefix"), desde=r.get("from"),
                hasta=r.get("to"), actual=r.get("current"),
                resolucion=str(r["resolution_number"]) if r.get("resolution_number") else None,
                vigente_desde=self._fecha_rango(r.get("start_date")), vigente_hasta=self._fecha_rango(r.get("end_date")),
                vencido=bool(r.get("is_expired")), activo=bool(r.get("is_active"))))
        return rangos

    def probar_conexion(self, cx: ConexionProveedor) -> EstadoCuenta:
        try:
            self._token(cx, forzar=True)
        except ErrorCredenciales as e:
            return EstadoCuenta(autenticado=False, detalle=e.detalle)
        estado = EstadoCuenta(autenticado=True)
        estado.rangos = self.listar_rangos(cx)
        resp = self._llamar(cx, "GET", "/v2/subscriptions")
        estado.suscripciones = _cuerpo_json(resp)
        return estado
