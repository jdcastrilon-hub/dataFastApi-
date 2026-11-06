"""Prueba de humo del proveedor de facturacion electronica contra su SANDBOX.

Uso (desde Backend/data-fastApi, con el venv):
    set PYTHONPATH=.
    venv\\Scripts\\python.exe scripts\\fe_prueba_humo.py --emp 1                 # solo conexion, rangos y cuota
    venv\\Scripts\\python.exe scripts\\fe_prueba_humo.py --emp 1 --emitir 3     # ademas emite hasta 3 facturas de prueba

- Lee las credenciales de la configuracion de la empresa (descifradas en memoria) y NUNCA las imprime.
- Se niega a correr si el ambiente de la empresa no es SANDBOX.
- El sandbox de Factus es PUBLICO (otros integradores ven los datos): las facturas de prueba usan un
  cliente SINTETICO; las lineas y los pagos salen de la venta indicada (--venta), que son solo productos.
- Cada factura emitida con exito en el sandbox no se puede borrar (solo las no validadas).
"""
import argparse
import json
import sys
import time
from datetime import date, timedelta
from decimal import Decimal

import app.main  # noqa: F401  (registra todos los modelos)
from app.core.Facturaelectronica import constructor_documento
from app.core.Facturaelectronica.documento_electronico import ClienteDE, PagoDE
from app.core.Facturaelectronica.proveedor_base import ErrorProveedor
from app.core.Facturaelectronica.proveedores import conexion_de_empresa
from app.database import SessionLocal

CLIENTE_SINTETICO = ClienteDE(
    tipo_documento="13", identificacion="123456789", persona_juridica=False, nombres="CLIENTE PRUEBA NEKOOR",
    direccion="CALLE 1 2-3", telefono="3000000000", pais="CO", municipio="76001")


def seccion(titulo: str) -> None:
    print(f"\n=== {titulo}")


def intentar(titulo: str, funcion):
    """Ejecuta un experimento y muestra el error clasificado en vez de abortar toda la prueba."""
    try:
        return funcion()
    except ErrorProveedor as e:
        print(f"  [{titulo}] {type(e).__name__} http={e.estado_http} incierto={e.incierto}: {e.detalle}")
        if e.cuerpo is not None:
            print("  cuerpo:", json.dumps(e.cuerpo, ensure_ascii=False)[:1500])
        return None


def resumen(r) -> str:
    return (f"validada={r.validada} numero={r.numero_texto!r} (prefijo={r.prefijo!r}, numero={r.numero}) "
            f"cufe={'si' if r.cufe else 'no'} qr={'si' if r.qr_url else 'no'} avisos DIAN={list(r.errores)[:6]} total={r.total}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--emp", type=int, required=True)
    ap.add_argument("--venta", type=int, default=502, help="venta de la que salen lineas y pagos")
    ap.add_argument("--emitir", type=int, default=0, help="maximo de facturas de prueba a crear en el sandbox")
    args = ap.parse_args()

    db = SessionLocal()
    adaptador, cx, ambiente = conexion_de_empresa(db, args.emp)
    if ambiente != "SANDBOX":
        print("Se niega a correr: la empresa no esta en ambiente SANDBOX.")
        return 1
    print(f"Proveedor {adaptador.codigo} | ambiente {ambiente} | {cx.url_base}")

    seccion("1. Autenticacion")
    inicio = time.monotonic()
    diag = intentar("login", lambda: adaptador.diagnostico_token(cx))
    print(f"  login: {diag} en {time.monotonic() - inicio:.2f}s")
    if diag is None:
        return 1

    seccion("2. Un login nuevo invalida el token anterior?")
    t1 = adaptador._iniciar_sesion(cx)
    t2 = adaptador._iniciar_sesion(cx)
    r = adaptador._enviar(cx, "GET", "/v2/numbering-ranges", token=t1.acceso, params={"filter[is_active]": 1})
    print(f"  token anterior tras un login nuevo -> HTTP {r.status_code} ({'sigue valido' if r.status_code == 200 else 'INVALIDADO'})")
    r = adaptador._enviar(cx, "GET", "/v2/numbering-ranges", token=t2.acceso, params={"filter[is_active]": 1})
    print(f"  token nuevo -> HTTP {r.status_code}")

    seccion("3. Rangos de facturacion, cuota y conexion")
    estado = intentar("probar_conexion", lambda: adaptador.probar_conexion(cx))
    rangos = []
    if estado:
        rangos = estado.rangos
        print("  autenticado:", estado.autenticado)
        for g in rangos:
            print(f"  rango id={g.id_externo} {g.documento!r} prefijo={g.prefijo} {g.desde}-{g.hasta} actual={g.actual} "
                  f"resolucion={g.resolucion} vigente_hasta={g.vigente_hasta} vencido={g.vencido}")
        print("  suscripciones:", json.dumps(estado.suscripciones, ensure_ascii=False)[:1200])

    if args.emitir <= 0:
        print("\n(sin --emitir: no se creo ninguna factura)")
        return 0

    seccion("4. Documento de prueba (cliente sintetico)")
    construido = constructor_documento.construir_documento(db, args.emp, args.venta)
    if not construido.completo:
        print("  la venta no arma documento completo:", construido.faltantes)
        return 1
    activos = [g for g in rangos if g.activo and not g.vencido]
    if not activos:
        print("  no hay un rango de facturacion activo y vigente en el sandbox: no se puede emitir.")
        return 1
    base = construido.documento.model_copy(update={
        "cliente": CLIENTE_SINTETICO, "enviar_email": False,
        "id_externo_rango": activos[0].id_externo if len(activos) > 1 else None})
    sello = int(time.time())
    creadas = 0

    def con_referencia(referencia: str, **cambios):
        return base.model_copy(update={"referencia": referencia, **cambios})

    seccion("5. Emitir una factura valida (descuento 15% + IVA 19%)")
    doc1 = con_referencia(f"NK-PRUEBA-{sello}-1")
    inicio = time.monotonic()
    r1 = intentar("emitir", lambda: adaptador.emitir(cx, doc1))
    if r1:
        creadas += 1
        print(f"  {time.monotonic() - inicio:.2f}s | {resumen(r1)}")
        print(f"  mis totales: neto={doc1.total_neto} desc={doc1.total_descuento} iva={doc1.total_impuestos} total={doc1.total} "
              f"| proveedor total={r1.total} | diferencia={(r1.total - doc1.total) if r1.total is not None else '?'}")
        print("  validada_en:", r1.validada_en)
        print("  payload enviado:", json.dumps(r1.payload, ensure_ascii=False))
        data = (r1.respuesta or {}).get("data", {})
        print("  claves de data:", sorted(data)[:40])

        seccion("6. Reenviar la MISMA referencia (debe devolver la existente)")
        inicio = time.monotonic()
        r1b = intentar("reenvio", lambda: adaptador.emitir(cx, doc1))
        if r1b:
            print(f"  {time.monotonic() - inicio:.2f}s | {resumen(r1b)} | mismo numero: {r1b.numero_texto == r1.numero_texto}")

        seccion("7. Consultar por referencia")
        resp = adaptador._llamar(cx, "GET", "/v2/bills", params={"filter[reference_code]": doc1.referencia})
        filas = adaptador._lista(resp.json())
        print(f"  filas: {len(filas)} | claves de la primera: {sorted(filas[0]) if filas else '-'}")
        c = intentar("consultar", lambda: adaptador.consultar_por_referencia(cx, doc1.referencia))
        print("  normalizada:", resumen(c) if c else None)
        print("  referencia inexistente ->", intentar("consultar", lambda: adaptador.consultar_por_referencia(cx, f"NK-NO-EXISTE-{sello}")))

    seccion("8. Payload invalido (unidad de medida inexistente): forma del error")
    malo_items = [base.items[0].model_copy(update={"unidad": "ZZZ"}), *base.items[1:]]
    intentar("datos", lambda: adaptador.emitir(cx, con_referencia(f"NK-PRUEBA-{sello}-2", items=malo_items)))

    if args.emitir >= 2 and creadas < args.emitir:
        seccion("9. Referencia larga (60 caracteres, con guiones y guion bajo)")
        larga = ("NK-PRUEBA-" + str(sello) + "_" + "A" * 60)[:60]
        r3 = intentar("referencia larga", lambda: adaptador.emitir(cx, con_referencia(larga)))
        if r3:
            creadas += 1
            print(f"  aceptada ({len(larga)} caracteres) | {resumen(r3)}")

    if args.emitir >= 3 and creadas < args.emitir:
        seccion("10. Factura a credito (payment_form 2 con due_date)")
        vence = date.today() + timedelta(days=30)
        pagos = [PagoDE(forma="2", medio=p.medio, importe=p.importe, vencimiento=vence) for p in base.pagos]
        r4 = intentar("credito", lambda: adaptador.emitir(cx, con_referencia(f"NK-PRUEBA-{sello}-4", forma_pago="2", pagos=pagos)))
        if r4:
            creadas += 1
            print(f"  {resumen(r4)}")

    seccion("Resumen")
    print(f"  facturas creadas en el sandbox: {creadas} (limite autorizado: {args.emitir})")
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
