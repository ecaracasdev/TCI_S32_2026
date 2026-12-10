"""EC-05: historia del repuesto, `GET /api/v0/stock/movimientos`.

Unitarias: el servicio con un repositorio en memoria, la ruta llamada como función (404,
filtros), los permisos sobre la dependencia de rol y la consulta compilada (filtros, orden y
vínculos con el origen). Una prueba con la base real de SQLite verifica el recorrido completo
pedido de compra → recepción → uso, recuperable desde la API.
"""

import importlib
import sqlite3
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import create_app
from autorizacion_roles import obtener_usuario_actual
from db.db_models.catalogo import RepuestoDb
from db.db_models.stock import MovimientoStockDb
from models.stock_mdl import MovimientoStockResponseDto
from repositories.stock_repository import RepositorioStock
from services.stock_service import ServicioStock
from tests.dobles import ROLES, SesionFalsa, correr, roles_permitidos, ruta, sql
from utils import load_config, update_config

stock_router = importlib.import_module("routers.stock_router")

LECTURA = {"empleado_mantenimiento", "encargado_mantenimiento", "gerencia_administracion"}
RUTA = "/api/v0/stock/movimientos"


def movimiento(id: int, tipo: str, **extra) -> MovimientoStockDb:
    datos = dict(
        id=id, repuesto_id=1, ubicacion_id=2, tipo_movimiento=tipo, cantidad=3,
        variacion_fisica=3, variacion_reservada=0, realizado_por_usuario_id=9,
        ocurrido_en=datetime(2026, 12, 1, 10, 0, tzinfo=UTC), motivo=None,
        item_recepcion_compra_id=None, uso_repuesto_reparacion_id=None, item_reserva_id=None,
    )
    datos.update(extra)
    return MovimientoStockDb(**datos)


class RepositorioFalso:
    def __init__(self, filas=(), repuestos=(1,)):
        self.filas = list(filas)
        self.repuestos = set(repuestos)
        self.llamadas = []
        self.sesion = SesionFalsa()

    async def obtener_repuesto(self, repuesto_id):
        return RepuestoDb(id=repuesto_id, codigo="R", nombre="R") if repuesto_id in self.repuestos else None

    async def listar_movimientos(self, offset, limit, repuesto_id, ubicacion_id):
        self.llamadas.append((offset, limit, repuesto_id, ubicacion_id))
        return self.filas, len(self.filas)


def fila(mov, pedido=None, reparacion=None, reserva=None):
    return (mov, "R-001", "Rodamiento", "A-01", "Estante A", pedido, reparacion, reserva)


# ---------- servicio ----------

def test_el_servicio_arma_la_pagina_con_el_origen_de_cada_movimiento():
    repo = RepositorioFalso([
        fila(movimiento(3, "consumo", uso_repuesto_reparacion_id=5, variacion_fisica=-3), reparacion=12),
        fila(movimiento(2, "recepcion_compra", item_recepcion_compra_id=4), pedido=8),
        fila(movimiento(1, "reserva", item_reserva_id=6, variacion_fisica=0, variacion_reservada=3), reserva=7),
    ])
    pagina = correr(ServicioStock(repo).listar_movimientos(0, 50, 1, None))

    assert (pagina["total"], pagina["offset"], pagina["limit"]) == (3, 0, 50)
    consumo, recepcion, reserva = pagina["items"]
    assert (consumo["tipo_movimiento"], consumo["reparacion_id"], consumo["pedido_compra_id"]) == ("consumo", 12, None)
    assert (recepcion["tipo_movimiento"], recepcion["pedido_compra_id"], recepcion["reparacion_id"]) == ("recepcion_compra", 8, None)
    assert (reserva["reserva_id"], reserva["variacion_reservada"]) == (7, 3)
    assert recepcion["repuesto"] == {"id": 1, "codigo": "R-001", "nombre": "Rodamiento"}
    assert recepcion["ubicacion"] == {"id": 2, "codigo": "A-01", "descripcion": "Estante A"}


def test_la_pagina_cumple_el_contrato_para_todos_los_tipos_de_movimiento():
    """Incluye recepcion_compra, que es lo que escribe la recepción real y antes no estaba en el contrato."""
    tipos = ["entrada", "recepcion_compra", "salida", "reserva", "liberacion", "consumo"]
    repo = RepositorioFalso([fila(movimiento(i + 1, tipo)) for i, tipo in enumerate(tipos)])
    pagina = correr(ServicioStock(repo).listar_movimientos(0, 50, None, None))
    for item in pagina["items"]:
        MovimientoStockResponseDto.model_validate(item)


def test_el_servicio_pasa_los_filtros_y_la_paginacion_al_repositorio():
    repo = RepositorioFalso()
    correr(ServicioStock(repo).listar_movimientos(10, 5, 4, 2))
    assert repo.llamadas == [(10, 5, 4, 2)]


# ---------- ruta ----------

def llamar(repo, **parametros):
    base = dict(offset=0, limit=50, repuesto_id=None, ubicacion_id=None, usuario=None)
    base.update(parametros)
    return correr(stock_router.listar_movimientos_stock(servicio=ServicioStock(repo), **base))


def test_un_repuesto_inexistente_responde_404_y_no_consulta_movimientos():
    repo = RepositorioFalso(repuestos=())
    respuesta = llamar(repo, repuesto_id=99)
    assert respuesta.status_code == 404
    assert b"repuesto_inexistente" in respuesta.body
    assert repo.llamadas == []


def test_sin_filtro_de_repuesto_no_valida_su_existencia():
    repo = RepositorioFalso(repuestos=())
    pagina = llamar(repo)
    assert pagina["items"] == []
    assert repo.llamadas == [(0, 50, None, None)]


def test_con_un_repuesto_existente_devuelve_su_historia():
    repo = RepositorioFalso([fila(movimiento(1, "recepcion_compra"), pedido=8)])
    pagina = llamar(repo, repuesto_id=1, ubicacion_id=2)
    assert pagina["items"][0]["pedido_compra_id"] == 8
    assert repo.llamadas == [(0, 50, 1, 2)]


def test_solo_empleado_encargado_y_gerencia_consultan_la_historia():
    assert roles_permitidos(ruta(stock_router.router, "GET", RUTA)) == LECTURA
    assert set(ROLES) - LECTURA == {"operario_maquina"}


# ---------- consulta ----------

def consulta(repuesto_id=None, ubicacion_id=None, offset=0, limit=50):
    sesion = SesionFalsa()
    correr(RepositorioStock(sesion).listar_movimientos(offset, limit, repuesto_id, ubicacion_id))
    return [sql(sentencia) for sentencia in sesion.sentencias]


def test_la_consulta_ordena_del_mas_reciente_al_mas_antiguo_y_pagina():
    _, pagina = consulta(offset=20, limit=10)
    texto, parametros = pagina
    assert "ORDER BY movimientos_stock.ocurrido_en DESC, movimientos_stock.id DESC" in texto
    assert 20 in parametros.values() and 10 in parametros.values()


def test_la_consulta_une_cada_movimiento_con_su_origen():
    texto, _ = consulta()[1]
    for union in (
        "LEFT OUTER JOIN items_recepcion_compra ON items_recepcion_compra.id = movimientos_stock.item_recepcion_compra_id",
        "LEFT OUTER JOIN recepciones_compra ON recepciones_compra.id = items_recepcion_compra.recepcion_id",
        "LEFT OUTER JOIN usos_repuestos_reparacion ON usos_repuestos_reparacion.id = movimientos_stock.uso_repuesto_reparacion_id",
        "LEFT OUTER JOIN items_reserva ON items_reserva.id = movimientos_stock.item_reserva_id",
    ):
        assert union in texto


def test_la_consulta_filtra_por_repuesto_y_ubicacion_tanto_el_total_como_la_pagina():
    total, pagina = consulta(repuesto_id=4, ubicacion_id=2)
    for texto, parametros in (total, pagina):
        assert "movimientos_stock.repuesto_id = " in texto
        assert "movimientos_stock.ubicacion_id = " in texto
        assert {4, 2} <= set(parametros.values())


def test_sin_filtros_la_consulta_no_restringe_por_repuesto_ni_ubicacion():
    for texto, _ in consulta():
        assert "movimientos_stock.repuesto_id =" not in texto
        assert "movimientos_stock.ubicacion_id =" not in texto


# ---------- recorrido completo con la base ----------

@pytest.fixture(autouse=True)
def aislar_configuracion():
    load_config(reload=True)
    yield
    load_config(reload=True)


def con_rol(app, rol: str) -> None:
    app.dependency_overrides[obtener_usuario_actual] = lambda: SimpleNamespace(
        id=9, roles=[SimpleNamespace(nombre=rol)]
    )


def test_la_historia_se_recupera_desde_la_api_con_pedido_recepcion_uso_y_reserva(tmp_path):
    ruta_db = tmp_path / "historia.sqlite3"
    load_config(reload=True)
    app = create_app(cfg=update_config({"database": {"DB_NAME": ruta_db.as_posix()}}))
    con_rol(app, "gerencia_administracion")
    with TestClient(app) as client:
        with sqlite3.connect(ruta_db) as db:
            db.execute("INSERT INTO ubicaciones (id, codigo) VALUES (1, 'A-01')")
            db.execute("INSERT INTO repuestos (id, codigo, nombre, stock_minimo, activo) VALUES "
                       "(1, 'R-001', 'Rodamiento', 1, 1), (2, 'R-002', 'Correa', 1, 1)")
            db.execute("INSERT INTO pedidos_compra (id, creada_por_usuario_id, urgencia, origen, estado) "
                       "VALUES (8, 9, 'normal', 'manual', 'recibido')")
            db.execute("INSERT INTO items_pedido_compra (id, pedido_compra_id, repuesto_id, cantidad_solicitada) "
                       "VALUES (20, 8, 1, 5)")
            db.execute("INSERT INTO recepciones_compra (id, pedido_compra_id, recibida_por_usuario_id) VALUES (30, 8, 9)")
            db.execute("INSERT INTO items_recepcion_compra (id, recepcion_id, item_pedido_compra_id, ubicacion_id, cantidad) "
                       "VALUES (40, 30, 20, 1, 5)")
            db.execute("INSERT INTO reservas (id, creada_por_usuario_id, titulo, planificada_para, estado) "
                       "VALUES (7, 9, 'Preventivo', '2026-12-20 10:00:00', 'activa')")
            db.execute("INSERT INTO items_reserva (id, reserva_id, repuesto_id, ubicacion_id, cantidad, cantidad_consumida) "
                       "VALUES (50, 7, 1, 1, 2, 0)")
            db.execute("INSERT INTO usos_repuestos_reparacion (id, reparacion_id, repuesto_id, cantidad, usada_por_usuario_id) "
                       "VALUES (60, 12, 1, 3, 9)")
            columnas = ("repuesto_id, ubicacion_id, tipo_movimiento, cantidad, variacion_fisica, "
                        "variacion_reservada, realizado_por_usuario_id, ocurrido_en, motivo, "
                        "item_recepcion_compra_id, uso_repuesto_reparacion_id, item_reserva_id")
            db.executemany(f"INSERT INTO movimientos_stock ({columnas}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
                (1, 1, "recepcion_compra", 5, 5, 0, 9, "2026-12-01 10:00:00", "Recepción", 40, None, None),
                (1, 1, "reserva", 2, 0, 2, 9, "2026-12-02 10:00:00", "Reserva", None, None, 50),
                (1, 1, "consumo", 3, -3, 0, 9, "2026-12-03 10:00:00", "Uso", None, 60, None),
                (2, 1, "entrada", 1, 1, 0, 9, "2026-12-04 10:00:00", "Otro repuesto", None, None, None),
            ])

        respuesta = client.get(f"{RUTA}?repuesto_id=1")
        assert respuesta.status_code == 200, respuesta.text
        pagina = respuesta.json()
        assert pagina["total"] == 3
        assert [(m["tipo_movimiento"], m["pedido_compra_id"], m["reserva_id"], m["reparacion_id"])
                for m in pagina["items"]] == [
            ("consumo", None, None, 12),
            ("reserva", None, 7, None),
            ("recepcion_compra", 8, None, None),
        ]
        assert all(m["repuesto"]["codigo"] == "R-001" for m in pagina["items"])

        todos = client.get(RUTA).json()
        assert todos["total"] == 4 and todos["items"][0]["repuesto"]["codigo"] == "R-002"
        assert client.get(f"{RUTA}?repuesto_id=1&limit=1&offset=1").json()["items"][0]["tipo_movimiento"] == "reserva"
        assert client.get(f"{RUTA}?repuesto_id=99").status_code == 404

        con_rol(app, "operario_maquina")
        assert client.get(f"{RUTA}?repuesto_id=1").status_code == 403
