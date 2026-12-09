"""Pruebas unitarias de reservas: RN-05 (reserva y liberación) y RN-10 (ejecución).

Sin base de datos ni HTTP: el servicio usa un repositorio en memoria que aplica las mismas
condiciones que las sentencias reales, las rutas se llaman como funciones y las reglas que
viven en SQL se verifican sobre la sentencia compilada. Las transiciones concurrentes están
en test_reservas_service.py y test_integracion_reservas_postgres.py (EC-03).
"""

import importlib
import json
from collections import defaultdict
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from db.db_models.catalogo import RepuestoDb, UbicacionDb
from db.db_models.reservas import ItemReservaDb, ReservaDb
from db.db_models.stock import MovimientoStockDb
from models.reserva_mdl import EjecutarReservaDto, ReservaCreateDto
from repositories.reservas_repository import RepositorioReservas
from services.reservas_service import ErrorReserva, ServicioReservas
from tests.dobles import SesionFalsa, correr, roles_permitidos, ruta, sql, usuario

reservas_router = importlib.import_module("routers.reservas_router")

EMPLEADO = 2
ENCARGADO = 3


class RepositorioEnMemoria:
    """Existencias por (repuesto, ubicación) con las condiciones de las sentencias reales."""

    def __init__(self, existencias: dict[tuple[int, int], tuple[int, int]]):
        self.existencias = {clave: list(valores) for clave, valores in existencias.items()}
        self.repuestos = {r: RepuestoDb(id=r, codigo=f"REP-{r}", nombre=f"Repuesto {r}") for r, _ in existencias}
        self.ubicaciones = {u: UbicacionDb(id=u, codigo=f"U-{u}") for _, u in existencias}
        self.reservas: dict[int, ReservaDb] = {}
        self.items: list[ItemReservaDb] = []
        self.movimientos: list[MovimientoStockDb] = []
        self.sesion = SesionFalsa()

    def existencia(self, repuesto_id: int, ubicacion_id: int) -> tuple[int, int]:
        return tuple(self.existencias[repuesto_id, ubicacion_id])

    def tipos_de_movimiento(self) -> list[str]:
        return [movimiento.tipo_movimiento for movimiento in self.movimientos]

    async def obtener_repuesto(self, repuesto_id):
        return self.repuestos.get(repuesto_id)

    async def obtener_ubicacion(self, ubicacion_id):
        return self.ubicaciones.get(ubicacion_id)

    async def obtener_reserva(self, reserva_id):
        return self.reservas.get(reserva_id)

    async def guardar(self, entidad):
        if isinstance(entidad, ReservaDb) and entidad.id is None:
            entidad.id = len(self.reservas) + 1
            self.reservas[entidad.id] = entidad
        elif isinstance(entidad, ItemReservaDb) and entidad.id is None:
            entidad.id = len(self.items) + 1
            self.items.append(entidad)
        elif isinstance(entidad, MovimientoStockDb):
            self.movimientos.append(entidad)
        return entidad

    async def items_por_reserva(self, reserva_ids):
        agrupados = defaultdict(list)
        for item in self.items:
            if item.reserva_id in reserva_ids:
                agrupados[item.reserva_id].append(
                    (item, self.repuestos[item.repuesto_id], self.ubicaciones[item.ubicacion_id])
                )
        return agrupados

    def _ajustar(self, clave, condicion, fisico=0, reservado=0) -> bool:
        if clave not in self.existencias or not condicion(*self.existencias[clave]):
            return False
        self.existencias[clave][0] += fisico
        self.existencias[clave][1] += reservado
        return True

    async def reservar(self, repuesto_id, ubicacion_id, cantidad):
        return self._ajustar((repuesto_id, ubicacion_id), lambda f, r: f - r >= cantidad, reservado=cantidad)

    async def liberar(self, repuesto_id, ubicacion_id, cantidad):
        return self._ajustar((repuesto_id, ubicacion_id), lambda f, r: r >= cantidad, reservado=-cantidad)

    async def consumir(self, repuesto_id, ubicacion_id, cantidad):
        return self._ajustar(
            (repuesto_id, ubicacion_id), lambda f, r: r >= cantidad and f >= cantidad, fisico=-cantidad, reservado=-cantidad
        )

    async def cambiar_estado(self, reserva_id, desde, hacia, **valores):
        reserva = self.reservas[reserva_id]
        if reserva.estado != desde:
            return False
        reserva.estado = hacia
        for campo, valor in valores.items():
            setattr(reserva, campo, valor)
        return True

    async def refrescar(self, entidad):
        return entidad


def nueva(*partidas: tuple[int, int, int]) -> dict:
    return {
        "titulo": "Preventivo de prueba",
        "motivo": "Cambio programado.",
        "planificada_para": datetime(2026, 12, 1, 8, tzinfo=UTC),
        "items": [{"repuesto_id": r, "ubicacion_id": u, "cantidad": c} for r, u, c in partidas],
    }


def preparar(existencias=None):
    repositorio = RepositorioEnMemoria(existencias or {(1, 1): (10, 0), (2, 2): (8, 0), (3, 1): (6, 2)})
    return repositorio, ServicioReservas(repositorio)


def cuerpo(respuesta) -> dict:
    return json.loads(respuesta.body)


# --- RN-05: crear una reserva ---------------------------------------------------------------


def test_rn05_la_reserva_aparta_stock_y_registra_el_movimiento():
    repositorio, servicio = preparar()

    creada = correr(servicio.crear(nueva((1, 1, 4)), EMPLEADO))

    assert creada.estado == "activa"
    assert creada.creada_por_usuario_id == EMPLEADO
    assert [(i.repuesto.id, i.ubicacion.id, i.cantidad, i.cantidad_consumida) for i in creada.items] == [(1, 1, 4, 0)]
    assert repositorio.existencia(1, 1) == (10, 4)
    assert repositorio.tipos_de_movimiento() == ["reserva"]
    assert repositorio.movimientos[0].variacion_reservada == 4
    assert repositorio.movimientos[0].variacion_fisica == 0


def test_rn05_lo_reservado_ya_no_esta_disponible():
    repositorio, servicio = preparar({(3, 1): (6, 2)})

    correr(servicio.crear(nueva((3, 1, 4)), EMPLEADO))
    with pytest.raises(ErrorReserva) as rechazo:
        correr(servicio.crear(nueva((3, 1, 1)), EMPLEADO))

    assert (rechazo.value.codigo_http, rechazo.value.codigo) == (409, "stock_insuficiente")
    assert repositorio.existencia(3, 1) == (6, 6)


def test_rn05_la_sentencia_de_reserva_compara_contra_el_disponible():
    sesion = SesionFalsa()

    correr(RepositorioReservas(sesion).reservar(1, 2, 3))

    texto, parametros = sql(sesion.sentencias[0])
    assert "cantidad_fisica - repuestos_x_ubicaciones.cantidad_reservada >=" in texto
    assert "SET cantidad_reservada=(repuestos_x_ubicaciones.cantidad_reservada +" in texto
    assert {parametros["repuesto_id_1"], parametros["ubicacion_id_1"]} == {1, 2}


def test_rn05_si_una_partida_no_alcanza_el_router_deshace_toda_la_reserva():
    repositorio, servicio = preparar({(1, 1): (10, 0), (2, 2): (1, 0)})

    respuesta = correr(reservas_router.crear_reserva(
        datos=ReservaCreateDto(**nueva((1, 1, 1), (2, 2, 2))), usuario=usuario(id=EMPLEADO), servicio=servicio
    ))

    assert respuesta.status_code == 409
    assert cuerpo(respuesta)["codigo"] == "stock_insuficiente"
    assert repositorio.sesion.rollback_hecho, "sin rollback quedaría reservada la primera partida"


# --- RN-05: liberar (permisos) y RN-10: ejecutar --------------------------------------------


def test_rn05_solo_el_encargado_libera():
    liberacion = ruta(reservas_router.router, "POST", "/api/v0/reservas/{reserva_id}/liberacion")
    assert roles_permitidos(liberacion) == {"encargado_mantenimiento"}


def test_rn10_ejecutar_descuenta_lo_consumido_y_libera_el_resto_de_cada_partida():
    repositorio, servicio = preparar()
    reserva = correr(servicio.crear(nueva((1, 1, 3), (2, 2, 2)), EMPLEADO))
    item1, item2 = (item.id for item in reserva.items)

    ejecutada = correr(servicio.ejecutar(
        repositorio.reservas[reserva.id], [{"item_reserva_id": item1, "cantidad_consumida": 2}], EMPLEADO
    ))

    assert ejecutada.estado == "ejecutada"
    assert ejecutada.ejecutada_en is not None
    assert {i.id: i.cantidad_consumida for i in ejecutada.items} == {item1: 2, item2: 0}
    assert repositorio.existencia(1, 1) == (8, 0)
    assert repositorio.existencia(2, 2) == (8, 0)
    assert repositorio.tipos_de_movimiento() == ["reserva", "reserva", "consumo", "liberacion", "liberacion"]


def test_rn10_si_falla_el_descuento_se_rechaza_y_el_router_deshace_todo():
    repositorio, servicio = preparar()
    reserva = correr(servicio.crear(nueva((1, 1, 2), (2, 2, 2)), EMPLEADO))
    del repositorio.existencias[2, 2]  # el descuento de la segunda partida va a fallar
    consumos = [{"item_reserva_id": item.id, "cantidad_consumida": 2} for item in reserva.items]

    respuesta = correr(reservas_router.ejecutar_reserva(
        reserva_id=reserva.id, datos=EjecutarReservaDto(items=consumos), usuario=usuario(id=EMPLEADO), servicio=servicio
    ))

    assert respuesta.status_code == 409
    assert cuerpo(respuesta)["codigo"] == "existencia_inconsistente"
    assert repositorio.sesion.rollback_hecho


# --- Errores --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("partidas", "codigo_http", "codigo"),
    [
        (((99, 1, 1),), 404, "repuesto_inexistente"),
        (((1, 99, 1),), 404, "ubicacion_inexistente"),
        (((1, 1, 1), (1, 1, 1)), 422, "partida_duplicada"),
    ],
)
def test_errores_al_crear_no_tocan_el_stock(partidas, codigo_http, codigo):
    repositorio, servicio = preparar()

    with pytest.raises(ErrorReserva) as rechazo:
        correr(servicio.crear(nueva(*partidas), EMPLEADO))

    assert (rechazo.value.codigo_http, rechazo.value.codigo) == (codigo_http, codigo)
    assert repositorio.existencia(1, 1) == (10, 0)
    assert repositorio.movimientos == []


@pytest.mark.parametrize("cambio", [{"items": []}, {"items": [{"repuesto_id": 1, "ubicacion_id": 1, "cantidad": 0}]}])
def test_la_reserva_exige_partidas_con_cantidad_positiva(cambio):
    with pytest.raises(ValidationError):
        ReservaCreateDto(**{**nueva((1, 1, 1)), **cambio})


@pytest.mark.parametrize(
    ("consumo", "codigo_http", "codigo"),
    [
        ({"cantidad_consumida": 3}, 409, "consumo_excedido"),
        ({"item_reserva_id": 999, "cantidad_consumida": 1}, 404, "partida_inexistente"),
    ],
)
def test_errores_al_ejecutar_dejan_la_reserva_activa(consumo, codigo_http, codigo):
    repositorio, servicio = preparar()
    reserva = correr(servicio.crear(nueva((1, 1, 2)), EMPLEADO))

    with pytest.raises(ErrorReserva) as rechazo:
        correr(servicio.ejecutar(
            repositorio.reservas[reserva.id], [{"item_reserva_id": reserva.items[0].id, **consumo}], EMPLEADO
        ))

    assert (rechazo.value.codigo_http, rechazo.value.codigo) == (codigo_http, codigo)
    assert repositorio.reservas[reserva.id].estado == "activa"


def test_reserva_inexistente_responde_404_en_consulta_liberacion_y_ejecucion():
    _, servicio = preparar()
    encargado = usuario(id=ENCARGADO)
    consumo = EjecutarReservaDto(items=[{"item_reserva_id": 1, "cantidad_consumida": 1}])

    respuestas = [
        correr(reservas_router.obtener_reserva(reserva_id=999, usuario=encargado, servicio=servicio)),
        correr(reservas_router.liberar_reserva(reserva_id=999, usuario=encargado, servicio=servicio)),
        correr(reservas_router.ejecutar_reserva(reserva_id=999, datos=consumo, usuario=encargado, servicio=servicio)),
    ]

    assert [(r.status_code, cuerpo(r)["codigo"]) for r in respuestas] == [(404, "reserva_inexistente")] * 3


# --- Listado y permisos ---------------------------------------------------------------------


def test_listado_filtra_por_estado_y_pagina_en_la_consulta():
    sesion = SesionFalsa(resultado_scalar=7)

    reservas, total = correr(RepositorioReservas(sesion).listar(10, 5, "liberada"))

    conteo, pagina = (sql(sentencia) for sentencia in sesion.sentencias)
    assert total == 7 and reservas == []
    assert "WHERE reservas.estado =" in conteo[0] and conteo[1]["estado_1"] == "liberada"
    assert "WHERE reservas.estado =" in pagina[0] and pagina[1]["estado_1"] == "liberada"
    assert "ORDER BY reservas.planificada_para, reservas.id" in pagina[0]
    assert (pagina[1]["param_1"], pagina[1]["param_2"]) == (5, 10)


def test_listado_sin_estado_no_filtra():
    sesion = SesionFalsa()

    correr(RepositorioReservas(sesion).listar(0, 50, None))

    assert all("WHERE" not in sql(sentencia)[0] for sentencia in sesion.sentencias)


@pytest.mark.parametrize(
    ("metodo", "camino", "permitidos"),
    [
        ("GET", "/api/v0/reservas", {"empleado_mantenimiento", "encargado_mantenimiento", "gerencia_administracion"}),
        ("GET", "/api/v0/reservas/{reserva_id}", {"empleado_mantenimiento", "encargado_mantenimiento", "gerencia_administracion"}),
        ("POST", "/api/v0/reservas", {"empleado_mantenimiento", "encargado_mantenimiento"}),
        ("POST", "/api/v0/reservas/{reserva_id}/ejecucion", {"empleado_mantenimiento", "encargado_mantenimiento"}),
        ("POST", "/api/v0/reservas/{reserva_id}/liberacion", {"encargado_mantenimiento"}),
    ],
)
def test_permisos_por_ruta(metodo, camino, permitidos):
    assert roles_permitidos(ruta(reservas_router.router, metodo, camino)) == permitidos
