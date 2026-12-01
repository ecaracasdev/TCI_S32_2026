"""Pruebas unitarias de las transiciones de reserva (EC-03, RN-05, RN-10).

El servicio se prueba con un repositorio en memoria que aplica las mismas condiciones
que las sentencias de la base, sin base de datos ni HTTP.
"""

import asyncio
from collections import defaultdict
from datetime import UTC, datetime

import pytest

from db.db_models.catalogo import RepuestoDb, UbicacionDb
from db.db_models.reservas import ItemReservaDb, ReservaDb
from db.db_models.stock import MovimientoStockDb
from services.reservas_service import ErrorReserva, ServicioReservas

ENCARGADO = 7


class RepositorioEnMemoria:
    """Guarda filas en diccionarios y aplica las condiciones de cada sentencia."""

    def __init__(self, fisico: int):
        self.repuesto = RepuestoDb(id=1, codigo="R-1", nombre="Rodamiento")
        self.ubicacion = UbicacionDb(id=1, codigo="DEP-1")
        self.existencia = {"fisico": fisico, "reservado": 0}
        self.filas_reserva: dict[int, dict] = {}
        self.items: list[ItemReservaDb] = []
        self.movimientos: list[MovimientoStockDb] = []

    def agregar_reserva(self, reserva_id: int, cantidad: int, estado: str = "activa") -> ReservaDb:
        """Crea una reserva ya persistida y devuelve una lectura de ella."""
        self.filas_reserva[reserva_id] = {"estado": estado}
        self.items.append(ItemReservaDb(id=reserva_id * 10, reserva_id=reserva_id, repuesto_id=1,
                                        ubicacion_id=1, cantidad=cantidad, cantidad_consumida=0))
        if estado == "activa":
            self.existencia["reservado"] += cantidad
        return self.leer(reserva_id)

    def leer(self, reserva_id: int) -> ReservaDb:
        """Lectura de la reserva como la haría una solicitud: puede quedar desactualizada."""
        return ReservaDb(id=reserva_id, creada_por_usuario_id=1, titulo=f"Reserva {reserva_id}",
                         planificada_para=datetime(2026, 12, 15, tzinfo=UTC),
                         creada_en=datetime(2026, 12, 1, tzinfo=UTC), **self.filas_reserva[reserva_id])

    async def items_por_reserva(self, reserva_ids):
        agrupados = defaultdict(list)
        for item in self.items:
            if item.reserva_id in reserva_ids:
                agrupados[item.reserva_id].append((item, self.repuesto, self.ubicacion))
        return agrupados

    async def cambiar_estado(self, reserva_id, desde, hacia, **valores):
        fila = self.filas_reserva[reserva_id]
        if fila["estado"] != desde:
            return False
        fila.update(estado=hacia, **valores)
        return True

    async def refrescar(self, reserva):
        for campo, valor in self.filas_reserva[reserva.id].items():
            setattr(reserva, campo, valor)
        return reserva

    async def liberar(self, repuesto_id, ubicacion_id, cantidad):
        if self.existencia["reservado"] < cantidad:
            return False
        self.existencia["reservado"] -= cantidad
        return True

    async def consumir(self, repuesto_id, ubicacion_id, cantidad):
        if self.existencia["reservado"] < cantidad or self.existencia["fisico"] < cantidad:
            return False
        self.existencia["fisico"] -= cantidad
        self.existencia["reservado"] -= cantidad
        return True

    async def guardar(self, entidad):
        if isinstance(entidad, MovimientoStockDb):
            self.movimientos.append(entidad)
        return entidad

    def movimientos_de(self, reserva_id: int) -> list[tuple[str, int]]:
        ids = {item.id for item in self.items if item.reserva_id == reserva_id}
        return [(m.tipo_movimiento, m.cantidad) for m in self.movimientos if m.item_reserva_id in ids]


def preparar(fisico: int = 10, cantidad_a: int = 3, cantidad_b: int = 3):
    repositorio = RepositorioEnMemoria(fisico)
    reserva_a = repositorio.agregar_reserva(1, cantidad_a)
    reserva_b = repositorio.agregar_reserva(2, cantidad_b)
    return repositorio, ServicioReservas(repositorio), reserva_a, reserva_b


def consumo(reserva_id: int, cantidad: int) -> list[dict]:
    return [{"item_reserva_id": reserva_id * 10, "cantidad_consumida": cantidad}]


def test_liberar_reserva_activa_devuelve_lo_reservado_y_registra_quien_autoriza():
    repositorio, servicio, reserva_a, _ = preparar()

    respuesta = asyncio.run(servicio.liberar(reserva_a, ENCARGADO))

    assert respuesta.estado == "liberada"
    assert respuesta.autorizada_por_usuario_id == ENCARGADO
    assert respuesta.liberada_en is not None
    assert repositorio.existencia == {"fisico": 10, "reservado": 3}
    assert repositorio.movimientos_de(1) == [("liberacion", 3)]


def test_segunda_liberacion_con_lectura_desactualizada_se_rechaza_sin_tocar_el_stock():
    repositorio, servicio, reserva_a, reserva_b = preparar()
    lectura_vieja = repositorio.leer(1)
    asyncio.run(servicio.liberar(reserva_a, ENCARGADO))

    with pytest.raises(ErrorReserva) as rechazo:
        asyncio.run(servicio.liberar(lectura_vieja, ENCARGADO))

    assert rechazo.value.codigo_http == 409
    assert rechazo.value.codigo == "reserva_no_activa"
    assert repositorio.existencia == {"fisico": 10, "reservado": 3}, "se tomó lo reservado por B"
    assert repositorio.movimientos_de(1) == [("liberacion", 3)]
    assert repositorio.filas_reserva[2]["estado"] == "activa"
    assert repositorio.movimientos_de(2) == []


def test_segunda_ejecucion_con_lectura_desactualizada_se_rechaza_sin_doble_consumo():
    repositorio, servicio, reserva_a, _ = preparar()
    lectura_vieja = repositorio.leer(1)
    asyncio.run(servicio.ejecutar(reserva_a, consumo(1, 2), ENCARGADO))

    # 1 unidad entra en lo que la partida todavía no consumió: solo la transición puede rechazarla.
    with pytest.raises(ErrorReserva) as rechazo:
        asyncio.run(servicio.ejecutar(lectura_vieja, consumo(1, 1), ENCARGADO))

    assert rechazo.value.codigo_http == 409
    assert rechazo.value.codigo == "reserva_no_activa"
    assert repositorio.existencia == {"fisico": 8, "reservado": 3}
    assert repositorio.movimientos_de(1) == [("consumo", 2), ("liberacion", 1)]
    assert repositorio.filas_reserva[2]["estado"] == "activa"


def test_liberar_despues_de_ejecutar_se_rechaza():
    repositorio, servicio, reserva_a, _ = preparar()
    lectura_vieja = repositorio.leer(1)
    asyncio.run(servicio.ejecutar(reserva_a, consumo(1, 3), ENCARGADO))

    with pytest.raises(ErrorReserva):
        asyncio.run(servicio.liberar(lectura_vieja, ENCARGADO))

    assert repositorio.filas_reserva[1]["estado"] == "ejecutada"
    assert repositorio.existencia == {"fisico": 7, "reservado": 3}


@pytest.mark.parametrize("estado", ["liberada", "ejecutada"])
def test_no_se_opera_sobre_una_reserva_que_ya_no_esta_activa(estado):
    repositorio = RepositorioEnMemoria(fisico=10)
    reserva = repositorio.agregar_reserva(1, 3, estado=estado)
    servicio = ServicioReservas(repositorio)

    for operacion in (servicio.liberar(reserva, ENCARGADO),
                      servicio.ejecutar(repositorio.leer(1), consumo(1, 1), ENCARGADO)):
        with pytest.raises(ErrorReserva) as rechazo:
            asyncio.run(operacion)
        assert rechazo.value.codigo == "reserva_no_activa"

    assert repositorio.filas_reserva[1]["estado"] == estado
    assert repositorio.movimientos == []


def test_rn10_consumir_todo_lo_reservado_descuenta_el_fisico_y_deja_reservado_en_cero():
    repositorio = RepositorioEnMemoria(fisico=10)
    reserva = repositorio.agregar_reserva(1, 3)
    servicio = ServicioReservas(repositorio)

    respuesta = asyncio.run(servicio.ejecutar(reserva, consumo(1, 3), ENCARGADO))

    assert respuesta.estado == "ejecutada"
    assert respuesta.ejecutada_en is not None
    assert respuesta.items[0].cantidad_consumida == 3
    assert repositorio.existencia == {"fisico": 7, "reservado": 0}
    assert repositorio.movimientos_de(1) == [("consumo", 3)]


def test_rn10_consumo_parcial_libera_lo_que_no_se_uso():
    repositorio = RepositorioEnMemoria(fisico=10)
    reserva = repositorio.agregar_reserva(1, 3)
    servicio = ServicioReservas(repositorio)

    asyncio.run(servicio.ejecutar(reserva, consumo(1, 2), ENCARGADO))

    assert repositorio.existencia == {"fisico": 8, "reservado": 0}
    assert repositorio.movimientos_de(1) == [("consumo", 2), ("liberacion", 1)]


def test_consumo_excedido_se_rechaza_antes_de_cambiar_el_estado():
    repositorio, servicio, reserva_a, _ = preparar()

    with pytest.raises(ErrorReserva) as rechazo:
        asyncio.run(servicio.ejecutar(reserva_a, consumo(1, 4), ENCARGADO))

    assert rechazo.value.codigo == "consumo_excedido"
    assert repositorio.filas_reserva[1]["estado"] == "activa"
    assert repositorio.existencia == {"fisico": 10, "reservado": 6}
    assert repositorio.movimientos == []
