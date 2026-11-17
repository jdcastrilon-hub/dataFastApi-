"""Proveedor de pruebas: no hace red. Permite probar el orquestador (reintentos, rechazos, conflictos,
paquete agotado) y trabajar sin conexion. El modo se elige con `ProveedorFalso.modo`."""
import itertools
import time
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Optional

from .documento_electronico import DocumentoElectronico
from .proveedor_base import (
    ConexionProveedor, ErrorConflicto, ErrorCredenciales, ErrorDatos, ErrorPaquete, ErrorTransitorio,
    EstadoCuenta, ProveedorFE, RangoProveedor, ResultadoEmision)

MODOS = ("ok", "datos", "transitorio", "transitorio_incierto", "conflicto", "paquete", "credenciales", "lento")


class ProveedorFalso(ProveedorFE):
    codigo = "FALSO"
    asigna_numero_fiscal = True

    modo: str = "ok"
    prefijo = "TEST"
    demora_seg = 0.5                         # solo en modo "lento"
    _consecutivo = itertools.count(1)
    # referencia -> resultado, para ser idempotente como el proveedor real con facturas validadas
    _emitidas: Dict[str, ResultadoEmision] = {}
    llamadas: Counter = Counter()            # referencia -> veces que se pidio emitir (detecta envios dobles)

    @classmethod
    def reiniciar(cls) -> None:
        cls.modo = "ok"
        cls._consecutivo = itertools.count(1)
        cls._emitidas = {}
        cls.llamadas = Counter()

    def a_json(self, documento: DocumentoElectronico) -> dict:
        return {"referencia": documento.referencia, "total": str(documento.total)}

    def emitir(self, cx: ConexionProveedor, documento: DocumentoElectronico,
               timeout_lectura: Optional[float] = None) -> ResultadoEmision:
        ProveedorFalso.llamadas[documento.referencia] += 1
        if documento.referencia in self._emitidas:
            return self._emitidas[documento.referencia]
        if self.modo == "datos":
            raise ErrorDatos("Datos rechazados (prueba): customer.identification: inválido", 422)
        if self.modo == "transitorio":
            raise ErrorTransitorio("Servicio no disponible (prueba)", 503)
        if self.modo == "transitorio_incierto":
            raise ErrorTransitorio("Sin respuesta (prueba)", incierto=True)
        if self.modo == "conflicto":
            raise ErrorConflicto("Factura pendiente por enviar a la DIAN (prueba)", 409)
        if self.modo == "paquete":
            raise ErrorPaquete("Sin paquete de documentos (prueba)", 402)
        if self.modo == "credenciales":
            raise ErrorCredenciales("Credenciales inválidas (prueba)", 401)
        if self.modo == "lento":
            time.sleep(self.demora_seg)
        numero = next(self._consecutivo)
        resultado = ResultadoEmision(
            validada=True, referencia=documento.referencia, prefijo=self.prefijo, numero=numero,
            numero_texto=f"{self.prefijo}{numero}", cufe=f"cufe-prueba-{documento.referencia}",
            qr_url="https://prueba.invalid/qr", public_url="https://prueba.invalid/factura",
            validada_en=datetime.utcnow(), total=documento.total,
            resolucion_numero="18760000001", resolucion_fecha=date(2019, 1, 19),
            resolucion_vigencia_hasta=date(2030, 1, 19), rango_desde=990000000, rango_hasta=995000000,
            payload={"referencia": documento.referencia})
        self._emitidas[documento.referencia] = resultado
        return resultado

    def consultar_por_referencia(self, cx: ConexionProveedor, referencia: str) -> Optional[ResultadoEmision]:
        return self._emitidas.get(referencia)

    def eliminar_no_validada(self, cx: ConexionProveedor, referencia: str) -> bool:
        return False                         # el falso solo guarda facturas validadas

    def listar_rangos(self, cx: ConexionProveedor) -> List[RangoProveedor]:
        return [RangoProveedor("1", "Factura electrónica de venta", self.prefijo, 1, 1000, 1, "000", None, False, True)]

    def probar_conexion(self, cx: ConexionProveedor) -> EstadoCuenta:
        return EstadoCuenta(autenticado=True, rangos=self.listar_rangos(cx), suscripciones={"prueba": True})
