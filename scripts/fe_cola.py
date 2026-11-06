"""Muestra la cola de facturas electronicas de una empresa (SOLO LECTURA): estado, numero fiscal, errores y
cuando se reintenta. Sirve mientras no exista el monitor en pantalla.

Uso (desde Backend/data-fastApi, con el venv):
    set PYTHONPATH=.
    venv\\Scripts\\python.exe scripts\\fe_cola.py --emp 1              # las ultimas 15
    venv\\Scripts\\python.exe scripts\\fe_cola.py --emp 1 --ultimas 40
    venv\\Scripts\\python.exe scripts\\fe_cola.py --emp 1 --detalle 523  # una factura completa (id_trans), con el JSON enviado
"""
import argparse
import json
import sys

import app.main  # noqa: F401  (registra todos los modelos)
from sqlalchemy import text
from app.database import SessionLocal


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--emp", type=int, required=True)
    ap.add_argument("--ultimas", type=int, default=15)
    ap.add_argument("--detalle", type=int, help="id_trans de una factura para ver todo su registro")
    args = ap.parse_args()

    with SessionLocal() as s:
        conf = s.execute(text("select activo, ambiente from m_facturacionelectronica where id_emp = :e"), {"e": args.emp}).first()
        print("Facturación electrónica:", "SIN CONFIGURAR" if conf is None else f"{'ACTIVA' if conf[0] else 'inactiva'} ({conf[1]})")
        latido = s.execute(text("select ultimo_ciclo, procesadas, host, pid, extract(epoch from now() - ultimo_ciclo)::int "
                                "from t_fe_latido where proceso = 'worker'")).first()
        if latido is None:
            print("Worker: nunca se ha ejecutado")
        else:
            hace = latido[4]
            print(f"Worker: último ciclo hace {hace}s ({'VIVO' if hace <= 60 else 'DETENIDO'}) | procesó {latido[1]} | {latido[2]} pid {latido[3]}")

        if args.detalle:
            fila = s.execute(text("select * from t_facturaelectronica where id_emp = :e and id_trans = :t"),
                             {"e": args.emp, "t": args.detalle}).mappings().first()
            if fila is None:
                print(f"\nLa venta {args.detalle} no tiene factura electrónica en cola.")
                return 1
            print()
            for clave, valor in fila.items():
                if clave in ("payload", "respuesta", "errores_dian") and valor is not None:
                    print(f"{clave}:\n{json.dumps(valor, ensure_ascii=False, indent=2)[:3500]}")
                else:
                    print(f"{clave}: {valor}")
            return 0

        filas = s.execute(text("""
            SELECT t.id_trans, t.estado, COALESCE(t.prefijo_fiscal || t.numero_fiscal::text, '-') AS numero, t.reference_code,
                   t.intentos, COALESCE(t.codigo_error, '-') AS codigo,
                   CASE WHEN t.estado = 'PENDIENTE' THEN GREATEST(extract(epoch from t.proximo_intento - now())::int, 0) END AS en_seg,
                   extract(epoch from now() - t.creada_en)::int / 60 AS edad_min, left(COALESCE(t.ultimo_error, ''), 90) AS error,
                   f.serie_docum || f.nro_docum::text AS cabecera
            FROM t_facturaelectronica t JOIN t_facturas f ON f.id_emp = t.id_emp AND f.id_trans = t.id_trans
            WHERE t.id_emp = :e ORDER BY t.id DESC LIMIT :n
        """), {"e": args.emp, "n": args.ultimas}).fetchall()
        if not filas:
            print("\n(la cola está vacía)")
            return 0
        print(f"\n{'venta':>6} {'estado':<11} {'número fiscal':<15} {'cabecera':<14} {'int':>3} {'código':<17} {'reintenta':>9} {'edad':>6}  referencia / error")
        for f in filas:
            reintenta = f"{f[6]}s" if f[6] is not None else "-"
            print(f"{f[0]:>6} {f[1]:<11} {f[2]:<15} {f[9] or '-':<14} {f[4]:>3} {f[5]:<17} {reintenta:>9} {f[7]:>5}m  {f[3]}" + (f"  | {f[8]}" if f[8] else ""))
        resumen = s.execute(text("select estado, count(*) from t_facturaelectronica where id_emp = :e group by 1 order by 1"), {"e": args.emp}).fetchall()
        print("\nTotales:", ", ".join(f"{e}={n}" for e, n in resumen))
    return 0


if __name__ == "__main__":
    sys.exit(main())
