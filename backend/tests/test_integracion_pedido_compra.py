"""Integración puntual de EC-01: un pedido de compra creado por la API queda en la base.

Este es el único test de pedidos de compra que levanta la app y una base SQLite: el resto de
``test_pedidos_compra.py`` es unitario. Acá se prueba lo que un test unitario no puede: que el
``POST /api/v0/pedidos-compra`` realmente escribe en las tablas, que el pedido se recupera con
sus partidas (incluso después de reiniciar la app) y que sigue por el circuito hasta la recepción.

Los datos los crea el propio test: no se usa ningún pedido de los datos de prueba.
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import create_app
from autenticacion_jwt import crear_hash_contrasena
from utils import load_config, update_config

CONTRASENA = "Prueba1234"
ROLES = {
    "empleado": "empleado_mantenimiento",
    "encargado": "encargado_mantenimiento",
}
CORREO = {"empleado": "empleado@test.com", "encargado": "encargado@test.com"}


def cargar_datos(base):
    """Usuarios con rol, una ubicación y un repuesto con 10 unidades."""
    conexion = sqlite3.connect(base)
    try:
        for rol_id, nombre_rol in enumerate(ROLES.values(), start=1):
            conexion.execute("INSERT INTO roles (id, nombre) VALUES (?, ?)", (rol_id, nombre_rol))
        for usuario_id, clave in enumerate(ROLES, start=2):
            conexion.execute(
                "INSERT INTO usuarios (id, nombre, apellido, genero, correo, hash_contrasena, verificado) "
                "VALUES (?, ?, 'Prueba', 'M', ?, ?, 1)",
                (usuario_id, clave.capitalize(), CORREO[clave], crear_hash_contrasena(CONTRASENA)),
            )
            conexion.execute(
                "INSERT INTO usuarios_x_roles (usuario_id, rol_id) VALUES (?, ?)",
                (usuario_id, usuario_id - 1),
            )
        conexion.execute("INSERT INTO ubicaciones (id, codigo, activo) VALUES (1, 'DEP-01', 1)")
        conexion.execute(
            "INSERT INTO repuestos (id, codigo, nombre, stock_minimo) VALUES (1, 'REP-01', 'Rodamiento', 5)"
        )
        conexion.execute(
            "INSERT INTO repuestos_x_ubicaciones (repuesto_id, ubicacion_id, cantidad_fisica, cantidad_reservada) "
            "VALUES (1, 1, 0, 0)"
        )
        conexion.commit()
    finally:
        conexion.close()


def nueva_app(base):
    configuracion = load_config(reload=True)
    jwt = configuracion.auth.JWT.model_copy(update={"HABILITADO": True})
    return create_app(
        cfg=update_config(
            {
                "database": {"DB_NAME": base.as_posix()},
                "auth": configuracion.auth.model_copy(update={"JWT": jwt}),
                "secrets": {"CLAVE_JWT": "x" * 64},
            }
        )
    )


@pytest.fixture
def base(tmp_path):
    ruta = tmp_path / "pedido_compra_integracion.db"
    with TestClient(nueva_app(ruta)):  # el arranque crea las tablas
        cargar_datos(ruta)
    yield ruta
    load_config(reload=True)


def encabezados(cliente, clave):
    respuesta = cliente.post(
        "/auth/token",
        data={"username": CORREO[clave], "password": CONTRASENA, "grant_type": "password"},
    )
    assert respuesta.status_code == 200, respuesta.text
    return {"Authorization": f"Bearer {respuesta.json()['access_token']}"}


def consulta(base, sql, parametros=()):
    conexion = sqlite3.connect(base)
    try:
        return conexion.execute(sql, parametros).fetchall()
    finally:
        conexion.close()


PEDIDO = {
    "urgencia": "urgente",
    "motivo": "Faltante en la lista de compras",
    "items": [{"repuesto_id": 1, "cantidad_solicitada": 5}],
}


def test_pedido_creado_por_la_api_queda_en_la_base_con_sus_partidas(base):
    with TestClient(nueva_app(base)) as cliente:
        creado = cliente.post(
            "/api/v0/pedidos-compra", headers=encabezados(cliente, "empleado"), json=PEDIDO
        )

        assert creado.status_code == 201, creado.text
        pedido_id = creado.json()["id"]

    # Se lee directo de la tabla, sin pasar por la API
    assert consulta(
        base,
        "SELECT estado, origen, urgencia, motivo, creada_por_usuario_id FROM pedidos_compra WHERE id = ?",
        (pedido_id,),
    ) == [("creado", "manual", "urgente", "Faltante en la lista de compras", 2)]
    assert consulta(
        base,
        "SELECT repuesto_id, cantidad_solicitada FROM items_pedido_compra WHERE pedido_compra_id = ?",
        (pedido_id,),
    ) == [(1, 5)]


def test_pedido_se_recupera_con_sus_partidas_despues_de_reiniciar_la_app(base):
    with TestClient(nueva_app(base)) as primera:
        pedido_id = primera.post(
            "/api/v0/pedidos-compra", headers=encabezados(primera, "empleado"), json=PEDIDO
        ).json()["id"]

    with TestClient(nueva_app(base)) as segunda:  # app nueva sobre la misma base: como recargar
        respuesta = segunda.get(
            f"/api/v0/pedidos-compra/{pedido_id}", headers=encabezados(segunda, "encargado")
        )
        listado = segunda.get("/api/v0/pedidos-compra", headers=encabezados(segunda, "encargado"))

    assert respuesta.status_code == 200, respuesta.text
    pedido = respuesta.json()
    assert (pedido["id"], pedido["estado"], pedido["urgencia"]) == (pedido_id, "creado", "urgente")
    assert [(i["repuesto"]["codigo"], i["cantidad_solicitada"]) for i in pedido["items"]] == [("REP-01", 5)]
    assert pedido_id in [p["id"] for p in listado.json()["items"]]


def test_pedido_rechazado_no_deja_nada_guardado(base):
    pedido_invalido = {"items": [{"repuesto_id": 999, "cantidad_solicitada": 5}]}

    with TestClient(nueva_app(base)) as cliente:
        respuesta = cliente.post(
            "/api/v0/pedidos-compra", headers=encabezados(cliente, "empleado"), json=pedido_invalido
        )

    assert respuesta.status_code == 404
    assert respuesta.json()["codigo"] == "repuesto_inexistente"
    assert consulta(base, "SELECT COUNT(*) FROM pedidos_compra") == [(0,)]
    assert consulta(base, "SELECT COUNT(*) FROM items_pedido_compra") == [(0,)]


def test_pedido_creado_sigue_por_aprobacion_hasta_la_recepcion_y_suma_stock(base):
    with TestClient(nueva_app(base)) as cliente:
        empleado = encabezados(cliente, "empleado")
        encargado = encabezados(cliente, "encargado")

        pedido_id = cliente.post("/api/v0/pedidos-compra", headers=empleado, json=PEDIDO).json()["id"]
        ruta = f"/api/v0/pedidos-compra/{pedido_id}"

        for paso, cuerpo, estado in [
            ("asignacion", {"asignado_a_usuario_id": 3}, "pendiente_revision"),
            ("revision", {}, "pendiente_aprobacion"),
            ("aprobacion", {}, "confirmado"),
        ]:
            respuesta = cliente.post(f"{ruta}/{paso}", headers=encargado, json=cuerpo)
            assert respuesta.status_code == 200, respuesta.text
            assert respuesta.json()["estado"] == estado

        item_id = cliente.get(ruta, headers=encargado).json()["items"][0]["id"]
        recepcion = cliente.post(
            f"{ruta}/recepciones",
            headers=encargado,
            json={"items": [{"item_pedido_compra_id": item_id, "ubicacion_id": 1, "cantidad": 5}]},
        )
        assert recepcion.status_code == 201, recepcion.text
        assert cliente.get(ruta, headers=encargado).json()["estado"] == "recibido"

    assert consulta(
        base,
        "SELECT cantidad_fisica FROM repuestos_x_ubicaciones WHERE repuesto_id = 1 AND ubicacion_id = 1",
    ) == [(5,)]
