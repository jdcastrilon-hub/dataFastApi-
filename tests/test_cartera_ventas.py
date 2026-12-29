"""La venta a credito alimenta la cartera (spec tesoreria/cartera-y-cobranza.md, 2026-12-22): anota la deuda, no mueve
caja y deja el medio de pago «Credito» de la empresa. De contado y POS no cambian."""
import secrets
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.core.Facturaelectronica import constructor_documento as constructor


def _uno(db, sql: str, **p):
    return db.execute(text(sql), p).scalar()


class Ctx:
    """Empresa nueva con un servicio (no mueve inventario), un documento de contado, uno de credito y una caja."""

    def __init__(self, db, empresa):
        self.db, self.empresa, e = db, empresa, empresa.id_emp
        self.como = (empresa.id_superadmin, e)
        self.hoy = _uno(db, "SELECT current_date")
        self.cliente = _uno(db, "SELECT id_cliente FROM m_clientes WHERE id_emp = :e LIMIT 1", e=e)
        self.id_credito = _uno(db, "SELECT id FROM m_mediopagos WHERE id_emp = :e AND es_credito", e=e)
        self.id_efectivo = _uno(db, "SELECT id FROM m_mediopagos WHERE id_emp = :e AND tipo = 'Efectivo'", e=e)
        self.bodega = _uno(db, "SELECT b.id FROM m_bodegas b JOIN m_sucursales s ON s.id = b.id_sucursal WHERE s.id_emp = :e LIMIT 1", e=e)
        self.estado = _uno(db, "SELECT id FROM m_estados WHERE id_emp = :e AND stock_estado_suma_en_tipo(:e, id, 'VENTAS') LIMIT 1", e=e)
        self.servicio = self._servicio()
        self.contado = self._documento("Contado")
        self.credito = self._documento("Credito")
        self.caja = _uno(db, """INSERT INTO m_cajas (id_emp, id_sucursal_emp, cod_caja, nom_caja, cajapos, status,
                                                    id_cliente, id_bodega, id_estado, documento, fecha_mod)
                                VALUES (:e, :s, '9', 'Caja prueba', false, true, :c, :b, :es, :d, now()) RETURNING id""",
                         e=e, s=empresa.id_sucursal, c=self.cliente, b=self.bodega, es=self.estado, d=self.contado)

    def _servicio(self) -> int:
        e, db = self.empresa.id_emp, self.db
        categoria = _uno(db, "SELECT id FROM m_categorias WHERE id_emp = :e LIMIT 1", e=e)
        sub = _uno(db, "INSERT INTO m_subcategorias (categoria_id, cod_subcategoria, nom_subcategoria) VALUES (:c, :k, 'Sub') RETURNING id",
                   c=categoria, k=secrets.token_hex(3))
        return _uno(db, """
            INSERT INTO m_articulos (cod_articulo, nom_articulo, id_negocio, id_categoria, id_subcategoria, id_unidad,
                                     id_tiposervicio, id_impuesto, fecha_mod, id_emp, activo_comercial)
            VALUES (:k, 'Servicio de prueba', (SELECT id FROM m_negocios WHERE id_emp = :e LIMIT 1), :cat, :sub,
                    (SELECT id FROM m_unidades WHERE id_emp = :e LIMIT 1),
                    (SELECT id FROM m_tiposervicio WHERE id_emp = :e AND NOT maneja_inventario LIMIT 1),
                    (SELECT id FROM m_impuesto WHERE id_emp = :e LIMIT 1), now(), :e, true) RETURNING id_articulo""",
                    k="SRV-" + secrets.token_hex(3), e=e, cat=categoria, sub=sub)

    def _documento(self, nombre: str) -> str:
        e, s, db = self.empresa.id_emp, self.empresa.id_sucursal, self.db
        existe = _uno(db, "SELECT 1 FROM m_documventas WHERE id_emp = :e AND id_sucursal_emp = :s AND documento = :d", e=e, s=s, d=nombre)
        if existe:
            return nombre
        prefijo = nombre[:3].upper()
        resolucion = _uno(db, "INSERT INTO m_resoluciones (id_emp, clase_docum, prefijo) VALUES (:e, 'Factura', :p) RETURNING id",
                          e=e, p=prefijo)
        db.execute(text("""
            INSERT INTO m_documventas (id_emp, id_sucursal_emp, documento, descripcion, serie_docum, clase_docum, secuencia,
                                       aplica_pos, activo, fecha_mod, id_resolucion)
            VALUES (:e, :s, :d, :d, :p, 'Factura', :sec, 'N', 'S', now(), :r)"""),
            {"e": e, "s": s, "d": nombre, "p": prefijo, "sec": f"{nombre}-01", "r": resolucion})
        return nombre

    def venta(self, api, documento: str, total: int = 119000, medio: int | None = None, **cambios) -> dict:
        codigo = api.get("/comercial/ventas/nuevo-codigo", self.como).json()["codigoUnico"]
        neto = Decimal(total)
        return {
            "idEmp": self.empresa.id_emp, "idCliente": self.cliente, "idSucursalEmp": self.empresa.id_sucursal,
            "fecDoc": f"{self.hoy}T10:00:00", "fecVenc": f"{self.hoy + timedelta(days=30)}T10:00:00",
            "documento": documento, "codigoUnico": codigo, "idBodega": self.bodega, "idEstado": self.estado,
            "idTurno": None, "idCaja": self.caja, "idLista": None, "impIgreso": str(neto), "impVuelto": "0",
            "impNeto": str(neto), "porcDescuento": "0", "impDescuento": "0", "impTotal": str(neto), "observaciones": "prueba",
            "impuesto1": "IVA", "valorImpuesto1": "0", "impuesto2": "N/A", "valorImpuesto2": "0",
            "impuesto3": "N/A", "valorImpuesto3": "0", "vista": "VentaDirect", "logs": [], "fechaMod": f"{self.hoy}T10:00:00",
            "detalles": [{"linea": 1, "idArticulo": self.servicio, "idCodBarra": 0, "precio": str(neto), "cantidad": 1,
                          "stock": 0, "idLote": 0, "porcDcto": "0", "importeDcto": "0", "impuesto1": "IVA", "idTasaimp1": 0,
                          "valorImpuesto1": "0", "impuesto2": "N/A", "idTasaimp2": 0, "valorImpuesto2": "0",
                          "impuesto3": "N/A", "idTasaimp3": 0, "valorImpuesto3": "0", "neto": str(neto), "importeTotal": str(neto)}],
            "detallesPago": [{"idMediopago": medio or self.id_efectivo, "importe": str(neto)}],
            **cambios,
        }

    def deuda(self, id_trans: int) -> list:
        return self.db.execute(text("""SELECT id_cliente, documento, nro_docum, importe, signo, fec_venc FROM p_carteraclientes
                                       WHERE id_trans = :t"""), {"t": id_trans}).all()

    def saldo(self, codigo_unico: int):
        return _uno(self.db, "SELECT saldo FROM s_carteraclientes WHERE id_emp = :e AND documento = 'Credito' AND nro_docum = :n",
                    e=self.empresa.id_emp, n=codigo_unico)

    def en_caja(self, id_trans: int) -> int:
        return _uno(self.db, "SELECT count(*) FROM p_movimientocajas WHERE id_trans = :t", t=id_trans)


@pytest.fixture
def ctx(db, empresa, monkeypatch):
    # Al guardar una venta la ruta cierra la conexion (antes de enviar a la DIAN); en la prueba eso descartaria los datos
    monkeypatch.setattr(db, "close", lambda: None)
    return Ctx(db, empresa)


def _guardar(api, ctx, cuerpo: dict) -> int:
    r = api.post("/comercial/ventas/save", ctx.como, json=cuerpo)
    assert r.status_code == 200, r.text
    return r.json()["data"]["idTrans"]


def test_cada_empresa_nace_con_el_medio_credito_y_no_se_ofrece_ni_se_elimina(api, ctx):
    assert ctx.id_credito is not None
    ofrecidos = [m["id"] for m in api.get("/comercial/mediopago/list", ctx.como).json()]
    assert ctx.id_efectivo in ofrecidos and ctx.id_credito not in ofrecidos
    r = api.delete(f"/comercial/mediopago/delete/{ctx.id_credito}", ctx.como)
    assert r.status_code == 400 and "crédito" in r.json()["detail"]


def test_la_venta_a_credito_anota_la_deuda_y_no_mueve_caja(api, ctx):
    cuerpo = ctx.venta(api, ctx.credito)  # el cliente manda efectivo y caja: se ignoran
    id_trans = _guardar(api, ctx, cuerpo)

    fila = ctx.deuda(id_trans)
    assert len(fila) == 1
    assert (fila[0].id_cliente, fila[0].documento, fila[0].nro_docum, fila[0].signo) == (ctx.cliente, "Credito", cuerpo["codigoUnico"], 1)
    assert fila[0].importe == Decimal("119000") and fila[0].fec_venc == ctx.hoy + timedelta(days=30)
    assert ctx.saldo(cuerpo["codigoUnico"]) == Decimal("119000")
    assert ctx.en_caja(id_trans) == 0
    assert _uno(ctx.db, "SELECT id_caja FROM t_facturas WHERE id_trans = :t", t=id_trans) is None
    pagos = ctx.db.execute(text("SELECT id_mediopago, importe FROM td_facturas_mediopago WHERE id_trans = :t"), {"t": id_trans}).all()
    assert [(p.id_mediopago, p.importe) for p in pagos] == [(ctx.id_credito, Decimal("119000"))]

    # La factura electronica sale a credito, con el codigo DIAN «no definido»
    faltantes = constructor._Faltantes()
    cab = {"id_emp": ctx.empresa.id_emp, "id_trans": id_trans, "fec_doc": ctx.hoy, "fec_venc": ctx.hoy + timedelta(days=30)}
    enviados = constructor._pagos(ctx.db, cab, constructor.FORMA_PAGO_CREDITO, faltantes)
    assert [p.medio for p in enviados] == ["1"]


def test_editar_una_venta_a_credito_actualiza_la_deuda(api, ctx):
    cuerpo = ctx.venta(api, ctx.credito)
    id_trans = _guardar(api, ctx, cuerpo)
    nuevo = ctx.venta(api, ctx.credito, total=200000, codigoUnico=cuerpo["codigoUnico"])
    r = api.put(f"/comercial/ventas/edit/{id_trans}", ctx.como, json=nuevo)
    assert r.status_code == 200, r.text
    assert len(ctx.deuda(id_trans)) == 1
    assert ctx.saldo(cuerpo["codigoUnico"]) == Decimal("200000")
    assert ctx.en_caja(id_trans) == 0


def test_de_contado_sigue_igual_y_no_admite_el_medio_credito(api, ctx):
    cuerpo = ctx.venta(api, ctx.contado)
    id_trans = _guardar(api, ctx, cuerpo)
    assert ctx.deuda(id_trans) == [] and ctx.en_caja(id_trans) == 1

    r = api.post("/comercial/ventas/save", ctx.como, json=ctx.venta(api, ctx.contado, medio=ctx.id_credito))
    assert r.status_code == 400 and "a crédito" in r.json()["detail"]


def test_una_venta_pos_a_credito_no_va_a_cartera(api, ctx):
    id_trans = _guardar(api, ctx, ctx.venta(api, ctx.contado))
    ctx.db.execute(text("UPDATE t_facturas SET documento = 'Credito', vista = 'VentaPOS' WHERE id_trans = :t"), {"t": id_trans})
    ctx.db.execute(text("CALL sp_comercial_ventapos('N', :t)"), {"t": id_trans})
    assert ctx.deuda(id_trans) == []
