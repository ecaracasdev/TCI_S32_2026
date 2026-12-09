"""EC-03: transiciones concurrentes de una reserva contra PostgreSQL.

Integración puntual: la protección depende de los bloqueos de fila de la base, que
un repositorio falso no puede reproducir. Se ejecuta solo si está definida
``TCI_TEST_POSTGRES_URL`` (por ejemplo ``postgresql+asyncpg://postgres:clave@localhost:5432/tci_test``).
La base indicada se vacía en cada test.
"""

import asyncio
import os
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

import db.db_models  # noqa: F401  registra todas las tablas en la metadata
from db.db_models.catalogo import RepuestoDb, RepuestoXUbicacionDb, UbicacionDb
from db.db_models.identidad import UsuarioDb
from db.db_models.reservas import ItemReservaDb, ReservaDb
from db.db_models.stock import MovimientoStockDb
from repositories.reservas_repository import RepositorioReservas
from services.reservas_service import ErrorReserva, ServicioReservas

URL = os.environ.get("TCI_TEST_POSTGRES_URL")

pytestmark = [
    pytest.mark.integracion,
    pytest.mark.skipif(not URL, reason="Definí TCI_TEST_POSTGRES_URL para correr la integración con PostgreSQL."),
]

FISICO_INICIAL = 10
CANTIDAD_A = 3
CANTIDAD_B = 3


async def preparar(motor, repuestos: int = 1) -> tuple[int, int]:
    """Crea el esquema y dos reservas activas, A y B, sobre el mismo stock."""
    async with motor.begin() as conexion:
        await conexion.run_sync(SQLModel.metadata.drop_all)
        await conexion.run_sync(SQLModel.metadata.create_all)

    sesiones = async_sessionmaker(motor, expire_on_commit=False)
    async with sesiones() as sesion:
        sesion.add(UsuarioDb(id=1, nombre="Encargado", apellido="Prueba", genero="M",
                             correo="encargado@test.com", hash_contrasena="x"))
        sesion.add(UbicacionDb(id=1, codigo="DEP-1"))
        for numero in range(1, repuestos + 1):
            sesion.add(RepuestoDb(id=numero, codigo=f"R-{numero}", nombre=f"Repuesto {numero}"))
        await sesion.flush()
        for numero in range(1, repuestos + 1):
            sesion.add(RepuestoXUbicacionDb(repuesto_id=numero, ubicacion_id=1, cantidad_fisica=FISICO_INICIAL))
        await sesion.commit()

        servicio = ServicioReservas(RepositorioReservas(sesion))
        planificada = datetime(2026, 12, 15, tzinfo=UTC)
        items_a = [{"repuesto_id": n, "ubicacion_id": 1, "cantidad": CANTIDAD_A} for n in range(1, repuestos + 1)]
        reserva_a = await servicio.crear(
            {"titulo": "A", "motivo": None, "planificada_para": planificada, "items": items_a}, usuario_id=1)
        reserva_b = await servicio.crear(
            {"titulo": "B", "motivo": None, "planificada_para": planificada,
             "items": [{"repuesto_id": 1, "ubicacion_id": 1, "cantidad": CANTIDAD_B}]}, usuario_id=1)
        await sesion.commit()
    return reserva_a.id, reserva_b.id


async def en_paralelo(motor, reserva_id: int, *operaciones):
    """Corre cada operación en su propia sesión, como solicitudes distintas.

    Todas leen la reserva antes de que alguna la modifique, que es el escenario de riesgo.
    Devuelve "ok" o el código HTTP del rechazo de cada una.
    """
    sesiones = async_sessionmaker(motor, expire_on_commit=False)
    barrera = asyncio.Barrier(len(operaciones))

    async def solicitud(operacion):
        async with sesiones() as sesion:
            servicio = ServicioReservas(RepositorioReservas(sesion))
            reserva = await servicio.repositorio.obtener_reserva(reserva_id)
            await barrera.wait()
            try:
                await operacion(servicio, reserva)
                await sesion.commit()
                return "ok"
            except ErrorReserva as rechazo:
                await sesion.rollback()
                return rechazo.codigo_http

    return await asyncio.gather(*(solicitud(operacion) for operacion in operaciones))


def liberar(servicio, reserva):
    return servicio.liberar(reserva, usuario_id=1)


def ejecutar(cantidad: int):
    async def operacion(servicio, reserva):
        items = (await servicio.repositorio.items_por_reserva([reserva.id]))[reserva.id]
        consumos = [{"item_reserva_id": item.id, "cantidad_consumida": cantidad} for item, _, _ in items]
        return await servicio.ejecutar(reserva, consumos, usuario_id=1)
    return operacion


async def estado(motor, reserva_a: int, reserva_b: int) -> dict:
    sesiones = async_sessionmaker(motor, expire_on_commit=False)
    async with sesiones() as sesion:
        existencia = await sesion.get(RepuestoXUbicacionDb, (1, 1))
        movimientos = dict((await sesion.execute(
            select(MovimientoStockDb.tipo_movimiento, func.count())
            .join(ItemReservaDb, ItemReservaDb.id == MovimientoStockDb.item_reserva_id)
            .where(ItemReservaDb.reserva_id == reserva_a)
            .group_by(MovimientoStockDb.tipo_movimiento)
        )).all())
        return {
            "fisico": existencia.cantidad_fisica,
            "reservado": existencia.cantidad_reservada,
            "a": (await sesion.get(ReservaDb, reserva_a)).estado,
            "b": (await sesion.get(ReservaDb, reserva_b)).estado,
            "movimientos_a": movimientos,
        }


def correr(prueba):
    async def principal():
        motor = create_async_engine(URL)
        try:
            await prueba(motor)
        finally:
            await motor.dispose()
    asyncio.run(principal())


def test_ec03_doble_liberacion_concurrente_un_exito_y_un_conflicto():
    async def prueba(motor):
        reserva_a, reserva_b = await preparar(motor)

        resultados = await en_paralelo(motor, reserva_a, liberar, liberar)

        assert sorted(resultados, key=str) == [409, "ok"]
        final = await estado(motor, reserva_a, reserva_b)
        assert final["a"] == "liberada"
        assert final["b"] == "activa"
        assert final["fisico"] == FISICO_INICIAL
        assert final["reservado"] == CANTIDAD_B, "la segunda liberación tomó lo reservado por B"
        assert final["movimientos_a"] == {"reserva": 1, "liberacion": 1}
    correr(prueba)


def test_ec03_doble_ejecucion_concurrente_un_exito_y_un_conflicto():
    async def prueba(motor):
        reserva_a, reserva_b = await preparar(motor)

        resultados = await en_paralelo(motor, reserva_a, ejecutar(2), ejecutar(2))

        assert sorted(resultados, key=str) == [409, "ok"]
        final = await estado(motor, reserva_a, reserva_b)
        assert final["a"] == "ejecutada"
        assert final["b"] == "activa"
        assert final["fisico"] == FISICO_INICIAL - 2, "hubo doble consumo"
        assert final["reservado"] == CANTIDAD_B, "la segunda ejecución tomó lo reservado por B"
        assert final["movimientos_a"] == {"reserva": 1, "consumo": 1, "liberacion": 1}
    correr(prueba)


def test_ec03_ejecucion_y_liberacion_concurrentes_solo_una_gana():
    async def prueba(motor):
        reserva_a, reserva_b = await preparar(motor)

        resultados = await en_paralelo(motor, reserva_a, ejecutar(2), liberar)

        assert sorted(resultados, key=str) == [409, "ok"]
        final = await estado(motor, reserva_a, reserva_b)
        assert final["b"] == "activa"
        assert final["reservado"] == CANTIDAD_B
        if final["a"] == "ejecutada":
            assert final["fisico"] == FISICO_INICIAL - 2
            assert final["movimientos_a"] == {"reserva": 1, "consumo": 1, "liberacion": 1}
        else:
            assert final["a"] == "liberada"
            assert final["fisico"] == FISICO_INICIAL
            assert final["movimientos_a"] == {"reserva": 1, "liberacion": 1}
    correr(prueba)


def test_ec03_rn10_ejecucion_descuenta_fisico_y_libera_reservado():
    async def prueba(motor):
        async with motor.begin() as conexion:
            await conexion.run_sync(SQLModel.metadata.drop_all)
        reserva_a, reserva_b = await preparar(motor)
        sesiones = async_sessionmaker(motor, expire_on_commit=False)
        async with sesiones() as sesion:
            servicio = ServicioReservas(RepositorioReservas(sesion))
            await servicio.liberar(await servicio.repositorio.obtener_reserva(reserva_b), usuario_id=1)
            await sesion.commit()

        assert await en_paralelo(motor, reserva_a, ejecutar(CANTIDAD_A)) == ["ok"]

        final = await estado(motor, reserva_a, reserva_b)
        assert (final["fisico"], final["reservado"]) == (FISICO_INICIAL - CANTIDAD_A, 0)
    correr(prueba)


def test_ec03_fallo_intermedio_revierte_stock_estado_y_movimientos():
    async def prueba(motor):
        reserva_a, reserva_b = await preparar(motor, repuestos=2)
        sesiones = async_sessionmaker(motor, expire_on_commit=False)
        antes = await estado(motor, reserva_a, reserva_b)

        async with sesiones() as sesion:
            repositorio = RepositorioReservas(sesion)
            consumir_real = repositorio.consumir
            llamadas = 0

            async def consumir_falla_en_la_segunda(*argumentos):
                nonlocal llamadas
                llamadas += 1
                return False if llamadas == 2 else await consumir_real(*argumentos)

            repositorio.consumir = consumir_falla_en_la_segunda
            servicio = ServicioReservas(repositorio)
            reserva = await repositorio.obtener_reserva(reserva_a)
            with pytest.raises(ErrorReserva):
                await ejecutar(1)(servicio, reserva)
            await sesion.rollback()

        assert llamadas == 2
        despues = await estado(motor, reserva_a, reserva_b)
        assert despues == antes
        async with sesiones() as sesion:
            consumidas = await sesion.scalars(
                select(ItemReservaDb.cantidad_consumida).where(ItemReservaDb.reserva_id == reserva_a))
            assert set(consumidas) == {0}
            otra = await sesion.get(RepuestoXUbicacionDb, (2, 1))
            assert (otra.cantidad_fisica, otra.cantidad_reservada) == (FISICO_INICIAL, CANTIDAD_A)
    correr(prueba)
