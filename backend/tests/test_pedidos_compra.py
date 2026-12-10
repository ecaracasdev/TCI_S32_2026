import importlib
import inspect
import json
from collections import defaultdict
from types import SimpleNamespace
from typing import Annotated

import pytest
from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError

from autorizacion_roles import obtener_usuario_actual
from db.db_models.compras import (
    ItemPedidoCompraDb,
    ItemRecepcionCompraDb,
    PedidoCompraDb,
    RecepcionCompraDb,
)
from models.compra_mdl import (
    AsignarPedidoCompraDto,
    CancelarPedidoCompraDto,
    EstadoPedidoDto,
    PedidoCompraCreateDto,
    RecepcionCompraCreateDto,
    RevisarPedidoCompraDto,
)
from services.pedidos_compra_service import (
    ErrorPedidoCompra,
    ServicioPedidosCompra,
)

# Se importa por ruta completa: ``routers`` re-exporta el APIRouter con el mismo nombre.
router = importlib.import_module("routers.pedidos_compra_router")

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


ESTADOS = [
    "creado",
    "pendiente_revision",
    "pendiente_aprobacion",
    "confirmado",
    "cancelado",
    "pendiente_recepcion",
    "recibido",
]
ROLES = [
    "operario_maquina",
    "empleado_mantenimiento",
    "encargado_mantenimiento",
    "gerencia_administracion",
]


# ---------------------------------------------------------------- dobles de prueba


class SesionFalsa:
    """Solo cuenta los rollback: es lo único que el router le pide a la sesión."""

    def __init__(self):
        self.rollbacks = 0

    async def rollback(self):
        self.rollbacks += 1


class RepoFalso:
    """Repositorio en memoria con la misma interfaz que ``RepositorioPedidosCompra``."""

    def __init__(self):
        self.sesion = SesionFalsa()
        self.pedidos = {}
        self.repuestos = {}
        self.ubicaciones = {}
        self.items = []
        self.recepciones = []
        self.items_recepcion = []
        self.movimientos = []
        self.incrementos = []
        self.guardados = []
        self.listados = []
        self.stock_actualiza = True
        self._ultimo_id = 100

    def _nuevo_id(self):
        self._ultimo_id += 1
        return self._ultimo_id

    async def obtener_pedido(self, pedido_id):
        return self.pedidos.get(pedido_id)

    async def obtener_repuesto(self, repuesto_id):
        return self.repuestos.get(repuesto_id)

    async def obtener_ubicacion(self, ubicacion_id):
        return self.ubicaciones.get(ubicacion_id)

    async def listar(self, offset, limit, estado):
        self.listados.append((offset, limit, estado))
        pedidos = [
            p for p in self.pedidos.values() if estado is None or p.estado == estado
        ]
        return pedidos[offset : offset + limit], len(pedidos)

    async def items_por_pedido(self, pedido_ids):
        agrupados = defaultdict(list)
        for item in self.items:
            if item.pedido_compra_id in pedido_ids:
                agrupados[item.pedido_compra_id].append(
                    (item, self.repuestos[item.repuesto_id])
                )
        return agrupados

    async def recepciones_por_pedido(self, pedido_ids):
        agrupados = defaultdict(list)
        for recepcion in self.recepciones:
            if recepcion.pedido_compra_id in pedido_ids:
                agrupados[recepcion.pedido_compra_id].append(recepcion)
        return agrupados

    async def items_por_recepcion(self, recepcion_ids):
        agrupados = defaultdict(list)
        for item in self.items_recepcion:
            if item.recepcion_id in recepcion_ids:
                agrupados[item.recepcion_id].append(
                    (item, self.ubicaciones[item.ubicacion_id])
                )
        return agrupados

    async def incrementar_stock(self, repuesto_id, ubicacion_id, cantidad):
        self.incrementos.append((repuesto_id, ubicacion_id, cantidad))
        return self.stock_actualiza

    async def guardar(self, entidad):
        if entidad.id is None:
            entidad.id = self._nuevo_id()
        self.guardados.append(entidad)
        if isinstance(entidad, PedidoCompraDb):
            self.pedidos[entidad.id] = entidad
        elif isinstance(entidad, ItemPedidoCompraDb):
            self.items.append(entidad)
        elif isinstance(entidad, RecepcionCompraDb):
            self.recepciones.append(entidad)
        elif isinstance(entidad, ItemRecepcionCompraDb):
            self.items_recepcion.append(entidad)
        return entidad

    async def guardar_movimiento(self, movimiento):
        self.movimientos.append(movimiento)


@pytest.fixture
def repo():
    repositorio = RepoFalso()
    repositorio.repuestos = {
        1: SimpleNamespace(id=1, codigo="R-001", nombre="Rodamiento"),
        2: SimpleNamespace(id=2, codigo="R-002", nombre="Correa"),
    }
    repositorio.ubicaciones = {
        10: SimpleNamespace(id=10, codigo="A-1", descripcion=None, activo=True),
        11: SimpleNamespace(id=11, codigo="B-2", descripcion=None, activo=True),
        99: SimpleNamespace(id=99, codigo="X-9", descripcion=None, activo=False),
    }
    return repositorio


@pytest.fixture
def servicio(repo):
    return ServicioPedidosCompra(repo)


def usuario_con_rol(rol):
    return SimpleNamespace(id=7, roles=[SimpleNamespace(nombre=rol)])


def pedido_en(repo, estado, pedido_id=1, partidas=((1, 1, 5),)):
    """Deja en el repo un pedido en ``estado`` con partidas ``(item_id, repuesto_id, cantidad)``."""
    pedido = PedidoCompraDb(
        id=pedido_id,
        creada_por_usuario_id=1,
        urgencia="normal",
        origen="manual",
        estado=estado,
    )
    repo.pedidos[pedido_id] = pedido
    for item_id, repuesto_id, cantidad in partidas:
        repo.items.append(
            ItemPedidoCompraDb(
                id=item_id,
                pedido_compra_id=pedido_id,
                repuesto_id=repuesto_id,
                cantidad_solicitada=cantidad,
            )
        )
    return pedido


def recepcion_previa(repo, pedido_id, item_id, ubicacion_id, cantidad, recepcion_id=50):
    repo.recepciones.append(RecepcionCompraDb(id=recepcion_id, pedido_compra_id=pedido_id))
    repo.items_recepcion.append(
        ItemRecepcionCompraDb(
            id=recepcion_id + 1000,
            recepcion_id=recepcion_id,
            item_pedido_compra_id=item_id,
            ubicacion_id=ubicacion_id,
            cantidad=cantidad,
        )
    )


def cuerpo(respuesta):
    return json.loads(respuesta.body)


# ------------------------------------------------------------------------ crear


async def test_crear_pedido_queda_creado_manual_y_con_sus_partidas(servicio, repo):
    pedido = await servicio.crear(
        {
            "items": [
                {"repuesto_id": 1, "cantidad_solicitada": 4},
                {"repuesto_id": 2, "cantidad_solicitada": 2},
            ],
            "motivo": "Faltante en línea 3",
        },
        usuario_id=7,
    )

    assert (pedido.estado, pedido.origen, pedido.urgencia) == ("creado", "manual", "normal")
    assert pedido.creada_por_usuario_id == 7
    assert pedido.motivo == "Faltante en línea 3"
    assert [(i.repuesto.id, i.cantidad_solicitada) for i in pedido.items] == [(1, 4), (2, 2)]


async def test_crear_pedido_respeta_la_urgencia_indicada(servicio):
    pedido = await servicio.crear(
        {"urgencia": "urgente", "items": [{"repuesto_id": 1, "cantidad_solicitada": 1}]}, 7
    )
    assert pedido.urgencia == "urgente"


async def test_crear_pedido_con_repuesto_repetido_devuelve_422_y_no_guarda(servicio, repo):
    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.crear(
            {
                "items": [
                    {"repuesto_id": 1, "cantidad_solicitada": 1},
                    {"repuesto_id": 1, "cantidad_solicitada": 2},
                ]
            },
            7,
        )
    assert (error.value.codigo_http, error.value.codigo) == (422, "partida_duplicada")
    assert repo.guardados == []


async def test_crear_pedido_con_repuesto_inexistente_devuelve_404_y_no_guarda(servicio, repo):
    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.crear({"items": [{"repuesto_id": 999, "cantidad_solicitada": 1}]}, 7)
    assert (error.value.codigo_http, error.value.codigo) == (404, "repuesto_inexistente")
    assert repo.guardados == []


# ------------------------------------------------------------- listar / obtener


async def test_listar_pasa_filtros_al_repositorio_y_devuelve_la_pagina(servicio, repo):
    pedido_en(repo, "creado", pedido_id=1)
    pedido_en(repo, "confirmado", pedido_id=2, partidas=((2, 2, 3),))

    pagina = await servicio.listar(offset=0, limit=10, estado="confirmado")

    assert repo.listados == [(0, 10, "confirmado")]
    assert (pagina["total"], pagina["offset"], pagina["limit"]) == (1, 0, 10)
    assert [p.id for p in pagina["items"]] == [2]


async def test_listar_respeta_offset_y_limit(servicio, repo):
    for numero in (1, 2, 3):
        pedido_en(repo, "creado", pedido_id=numero, partidas=((numero, 1, 1),))

    pagina = await servicio.listar(offset=1, limit=1, estado=None)

    assert pagina["total"] == 3
    assert [p.id for p in pagina["items"]] == [2]


async def test_obtener_devuelve_el_pedido_con_sus_partidas(servicio, repo):
    pedido_en(repo, "creado", partidas=((1, 1, 5), (2, 2, 3)))
    pedido = await servicio.obtener(1)
    assert [(i.id, i.cantidad_solicitada) for i in pedido.items] == [(1, 5), (2, 3)]


async def test_obtener_pedido_inexistente_devuelve_404(servicio):
    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.obtener(999)
    assert (error.value.codigo_http, error.value.codigo) == (404, "pedido_compra_inexistente")


# ------------------------------------------------- transiciones (cada una, válida e inválida)

# operación -> (estado desde el que se permite, estado al que pasa)
TRANSICIONES = {
    "asignar": ("creado", "pendiente_revision"),
    "revisar": ("pendiente_revision", "pendiente_aprobacion"),
    "aprobar": ("pendiente_aprobacion", "confirmado"),
    "cancelar": ("pendiente_aprobacion", "cancelado"),
    "confirmar": ("confirmado", "pendiente_recepcion"),
}


async def ejecutar(servicio, operacion, pedido):
    if operacion == "asignar":
        return await servicio.asignar(pedido, {"asignado_a_usuario_id": 3})
    if operacion == "revisar":
        return await servicio.revisar(pedido, {}, usuario_id=7)
    if operacion == "aprobar":
        return await servicio.aprobar(pedido, {}, usuario_id=7)
    if operacion == "cancelar":
        return await servicio.cancelar(pedido, {"motivo": "Ya no se necesita"})
    return await servicio.confirmar(pedido)


@pytest.mark.parametrize("operacion", TRANSICIONES)
async def test_transicion_valida_cambia_al_estado_siguiente(servicio, repo, operacion):
    desde, hacia = TRANSICIONES[operacion]
    pedido = pedido_en(repo, desde)

    resultado = await ejecutar(servicio, operacion, pedido)

    assert resultado.estado == hacia
    assert repo.pedidos[1].estado == hacia


TRANSICIONES_INVALIDAS = [
    (operacion, estado)
    for operacion, (desde, _) in TRANSICIONES.items()
    for estado in ESTADOS
    if estado != desde
]


@pytest.mark.parametrize("operacion,estado", TRANSICIONES_INVALIDAS)
async def test_transicion_invalida_devuelve_409_y_no_modifica_el_pedido(
    servicio, repo, operacion, estado
):
    pedido = pedido_en(repo, estado)

    with pytest.raises(ErrorPedidoCompra) as error:
        await ejecutar(servicio, operacion, pedido)

    assert (error.value.codigo_http, error.value.codigo) == (409, "estado_pedido_invalido")
    assert pedido.estado == estado
    assert repo.guardados == []


async def test_asignar_guarda_al_responsable(servicio, repo):
    pedido = pedido_en(repo, "creado")
    resultado = await servicio.asignar(pedido, {"asignado_a_usuario_id": 3})
    assert resultado.asignado_a_usuario_id == 3


async def test_revisar_registra_quien_reviso_y_cuando(servicio, repo):
    pedido = pedido_en(repo, "pendiente_revision")
    resultado = await servicio.revisar(pedido, {"observaciones": "Cantidad OK"}, usuario_id=7)
    assert resultado.revision_resuelta_por_usuario_id == 7
    assert resultado.revision_resuelta_en is not None
    assert resultado.motivo == "Cantidad OK"


async def test_aprobar_registra_al_responsable_y_las_observaciones(servicio, repo):
    pedido = pedido_en(repo, "pendiente_aprobacion")
    pedido.motivo = "Faltante"
    resultado = await servicio.aprobar(pedido, {"observaciones": "Aprobado"}, usuario_id=7)
    assert resultado.revision_resuelta_por_usuario_id == 7
    assert resultado.motivo == "Faltante\nAprobado"


async def test_cancelar_guarda_el_motivo_de_cancelacion(servicio, repo):
    pedido = pedido_en(repo, "pendiente_aprobacion")
    resultado = await servicio.cancelar(pedido, {"motivo": "Duplicado"})
    assert (resultado.estado, resultado.motivo_cancelacion) == ("cancelado", "Duplicado")


@pytest.mark.parametrize("estado", ["cancelado", "recibido"])
async def test_estados_finales_no_admiten_ninguna_transicion(servicio, repo, estado):
    for operacion in TRANSICIONES:
        pedido = pedido_en(repo, estado)
        with pytest.raises(ErrorPedidoCompra) as error:
            await ejecutar(servicio, operacion, pedido)
        assert error.value.codigo_http == 409


# ----------------------------------------------------------------------- recibir


def partida(item_id=1, ubicacion_id=10, cantidad=5):
    return {"item_pedido_compra_id": item_id, "ubicacion_id": ubicacion_id, "cantidad": cantidad}


async def test_recibir_todo_suma_stock_deja_movimiento_y_cierra_el_pedido(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    recepcion = await servicio.recibir(pedido, {"items": [partida(cantidad=5)]}, usuario_id=7)

    assert repo.incrementos == [(1, 10, 5)]
    assert pedido.estado == "recibido"
    assert [(i.item_pedido_compra_id, i.cantidad, i.ubicacion.id) for i in recepcion.items] == [
        (1, 5, 10)
    ]
    movimiento = repo.movimientos[0]
    assert (movimiento.repuesto_id, movimiento.ubicacion_id) == (1, 10)
    assert movimiento.tipo_movimiento == "recepcion_compra"
    assert (movimiento.cantidad, movimiento.variacion_fisica, movimiento.variacion_reservada) == (
        5,
        5,
        0,
    )
    assert movimiento.realizado_por_usuario_id == 7


async def test_recibir_parte_deja_el_pedido_pendiente_de_recepcion(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    await servicio.recibir(pedido, {"items": [partida(cantidad=2)]}, usuario_id=7)

    assert pedido.estado == "pendiente_recepcion"
    assert repo.incrementos == [(1, 10, 2)]


async def test_recibir_el_resto_en_una_segunda_recepcion_cierra_el_pedido(servicio, repo):
    pedido = pedido_en(repo, "pendiente_recepcion", partidas=((1, 1, 5),))
    recepcion_previa(repo, 1, item_id=1, ubicacion_id=10, cantidad=2)

    await servicio.recibir(pedido, {"items": [partida(cantidad=3)]}, usuario_id=7)

    assert pedido.estado == "recibido"


async def test_recibir_con_varias_partidas_solo_cierra_si_todas_estan_completas(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5), (2, 2, 3)))

    await servicio.recibir(pedido, {"items": [partida(1, 10, 5)]}, usuario_id=7)

    assert pedido.estado == "pendiente_recepcion"


async def test_recibir_el_mismo_item_en_dos_ubicaciones_suma_ambas_cantidades(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    await servicio.recibir(
        pedido, {"items": [partida(1, 10, 3), partida(1, 11, 2)]}, usuario_id=7
    )

    assert pedido.estado == "recibido"
    assert repo.incrementos == [(1, 10, 3), (1, 11, 2)]


async def test_recibir_mas_de_lo_solicitado_devuelve_409_sin_tocar_el_stock(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.recibir(pedido, {"items": [partida(cantidad=6)]}, usuario_id=7)

    assert (error.value.codigo_http, error.value.codigo) == (409, "recepcion_excedida")
    assert repo.incrementos == []
    assert repo.movimientos == []


async def test_recibir_mas_de_lo_pendiente_tras_una_recepcion_previa_devuelve_409(servicio, repo):
    pedido = pedido_en(repo, "pendiente_recepcion", partidas=((1, 1, 5),))
    recepcion_previa(repo, 1, item_id=1, ubicacion_id=10, cantidad=4)

    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.recibir(pedido, {"items": [partida(cantidad=2)]}, usuario_id=7)

    assert error.value.codigo == "recepcion_excedida"
    assert repo.incrementos == []


@pytest.mark.parametrize("estado", [e for e in ESTADOS if e not in ("confirmado", "pendiente_recepcion")])
async def test_recibir_en_estado_incorrecto_devuelve_409(servicio, repo, estado):
    pedido = pedido_en(repo, estado)

    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.recibir(pedido, {"items": [partida()]}, usuario_id=7)

    assert (error.value.codigo_http, error.value.codigo) == (409, "estado_pedido_invalido")
    assert repo.incrementos == []


async def test_recibir_partida_de_otro_pedido_devuelve_404(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.recibir(pedido, {"items": [partida(item_id=777)]}, usuario_id=7)

    assert (error.value.codigo_http, error.value.codigo) == (404, "partida_inexistente")


@pytest.mark.parametrize("ubicacion_id", [555, 99], ids=["inexistente", "inactiva"])
async def test_recibir_en_ubicacion_invalida_devuelve_404(servicio, repo, ubicacion_id):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.recibir(pedido, {"items": [partida(ubicacion_id=ubicacion_id)]}, 7)

    assert (error.value.codigo_http, error.value.codigo) == (404, "ubicacion_inexistente")
    assert repo.incrementos == []


async def test_recibir_la_misma_partida_y_ubicacion_dos_veces_devuelve_422(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.recibir(
            pedido, {"items": [partida(cantidad=1), partida(cantidad=2)]}, usuario_id=7
        )

    assert (error.value.codigo_http, error.value.codigo) == (422, "partida_duplicada")


async def test_recibir_con_existencia_que_no_se_actualiza_devuelve_409(servicio, repo):
    pedido = pedido_en(repo, "confirmado", partidas=((1, 1, 5),))
    repo.stock_actualiza = False

    with pytest.raises(ErrorPedidoCompra) as error:
        await servicio.recibir(pedido, {"items": [partida()]}, usuario_id=7)

    assert (error.value.codigo_http, error.value.codigo) == (409, "existencia_inconsistente")
    assert repo.movimientos == []


# ---------------------------------------- endpoints (llamados como funciones, sin app)

# endpoint -> argumentos extra, además de pedido_id, usuario y servicio
ENDPOINTS_CON_PEDIDO = {
    "obtener": (router.obtener_pedido_compra, {}),
    "asignar": (router.asignar_pedido_compra, {"datos": AsignarPedidoCompraDto(asignado_a_usuario_id=3)}),
    "revisar": (router.revisar_pedido_compra, {"datos": RevisarPedidoCompraDto()}),
    "aprobar": (router.aprobar_pedido_compra, {"datos": RevisarPedidoCompraDto()}),
    "cancelar": (router.cancelar_pedido_compra, {"datos": CancelarPedidoCompraDto(motivo="x")}),
    "confirmar": (router.confirmar_pedido_compra, {}),
    "recepcion": (
        router.registrar_recepcion_compra,
        {"datos": RecepcionCompraCreateDto(items=[partida()])},
    ),
}


@pytest.mark.parametrize("nombre", ENDPOINTS_CON_PEDIDO)
async def test_endpoint_con_pedido_inexistente_responde_404(servicio, nombre):
    funcion, extra = ENDPOINTS_CON_PEDIDO[nombre]

    respuesta = await funcion(
        pedido_id=999, usuario=usuario_con_rol("encargado_mantenimiento"), servicio=servicio, **extra
    )

    assert respuesta.status_code == 404
    assert cuerpo(respuesta)["codigo"] == "pedido_compra_inexistente"


@pytest.mark.parametrize(
    "funcion,estado_invalido,extra",
    [
        (router.asignar_pedido_compra, "recibido", {"datos": AsignarPedidoCompraDto(asignado_a_usuario_id=3)}),
        (router.revisar_pedido_compra, "creado", {"datos": RevisarPedidoCompraDto()}),
        (router.aprobar_pedido_compra, "creado", {"datos": RevisarPedidoCompraDto()}),
        (router.cancelar_pedido_compra, "creado", {"datos": CancelarPedidoCompraDto(motivo="x")}),
        (router.confirmar_pedido_compra, "creado", {}),
        (
            router.registrar_recepcion_compra,
            "creado",
            {"datos": RecepcionCompraCreateDto(items=[partida()])},
        ),
    ],
    ids=["asignar", "revisar", "aprobar", "cancelar", "confirmar", "recepcion"],
)
async def test_endpoint_con_estado_invalido_responde_409_y_hace_rollback(
    servicio, repo, funcion, estado_invalido, extra
):
    pedido_en(repo, estado_invalido)

    respuesta = await funcion(
        pedido_id=1, usuario=usuario_con_rol("encargado_mantenimiento"), servicio=servicio, **extra
    )

    assert respuesta.status_code == 409
    assert cuerpo(respuesta)["codigo"] == "estado_pedido_invalido"
    assert repo.sesion.rollbacks == 1


async def test_endpoint_crear_usa_el_id_del_usuario_autenticado(servicio):
    datos = PedidoCompraCreateDto(items=[{"repuesto_id": 1, "cantidad_solicitada": 2}])

    pedido = await router.crear_pedido_compra(
        datos=datos, usuario=usuario_con_rol("empleado_mantenimiento"), servicio=servicio
    )

    assert pedido.creada_por_usuario_id == 7
    assert pedido.estado == "creado"


async def test_endpoint_crear_con_repuesto_inexistente_responde_404_y_hace_rollback(servicio, repo):
    datos = PedidoCompraCreateDto(items=[{"repuesto_id": 999, "cantidad_solicitada": 2}])

    respuesta = await router.crear_pedido_compra(
        datos=datos, usuario=usuario_con_rol("empleado_mantenimiento"), servicio=servicio
    )

    assert respuesta.status_code == 404
    assert repo.sesion.rollbacks == 1


async def test_endpoint_aprobar_ok_no_hace_rollback(servicio, repo):
    pedido_en(repo, "pendiente_aprobacion")

    pedido = await router.aprobar_pedido_compra(
        pedido_id=1,
        datos=RevisarPedidoCompraDto(),
        usuario=usuario_con_rol("encargado_mantenimiento"),
        servicio=servicio,
    )

    assert pedido.estado == "confirmado"
    assert repo.sesion.rollbacks == 0


async def test_endpoint_recepcion_excedida_responde_409_y_hace_rollback(servicio, repo):
    pedido_en(repo, "confirmado", partidas=((1, 1, 5),))

    respuesta = await router.registrar_recepcion_compra(
        pedido_id=1,
        datos=RecepcionCompraCreateDto(items=[partida(cantidad=6)]),
        usuario=usuario_con_rol("encargado_mantenimiento"),
        servicio=servicio,
    )

    assert respuesta.status_code == 409
    assert cuerpo(respuesta)["codigo"] == "recepcion_excedida"
    assert repo.sesion.rollbacks == 1


# --------------------------------------- permisos, sobre la dependencia de autorización

LECTURA = {"encargado_mantenimiento", "gerencia_administracion"}
CREACION = {"empleado_mantenimiento", "encargado_mantenimiento"}
GESTION = {"encargado_mantenimiento"}

# endpoint -> roles que la matriz de permisos (docs/actores.md, CUN-03) deja pasar
PERMISOS = {
    router.listar_pedidos_compra: LECTURA,
    router.obtener_pedido_compra: LECTURA,
    router.crear_pedido_compra: CREACION,
    router.asignar_pedido_compra: GESTION,
    router.revisar_pedido_compra: GESTION,
    router.aprobar_pedido_compra: GESTION,
    router.cancelar_pedido_compra: GESTION,
    router.confirmar_pedido_compra: GESTION,
    router.registrar_recepcion_compra: GESTION,
}


def dependencia_de(endpoint):
    return inspect.signature(endpoint).parameters["usuario"].default.dependency


@pytest.mark.parametrize("endpoint", PERMISOS, ids=lambda e: e.__name__)
@pytest.mark.parametrize("rol", ROLES)
async def test_cada_endpoint_deja_pasar_solo_a_los_roles_permitidos(endpoint, rol):
    dependencia = dependencia_de(endpoint)
    usuario = usuario_con_rol(rol)

    if rol in PERMISOS[endpoint]:
        assert await dependencia(usuario=usuario) is usuario
    else:
        with pytest.raises(HTTPException) as error:
            await dependencia(usuario=usuario)
        assert error.value.status_code == 403


@pytest.mark.parametrize("endpoint", PERMISOS, ids=lambda e: e.__name__)
async def test_un_usuario_sin_roles_recibe_403(endpoint):
    with pytest.raises(HTTPException) as error:
        await dependencia_de(endpoint)(usuario=SimpleNamespace(id=7, roles=[]))
    assert error.value.status_code == 403


@pytest.mark.parametrize("endpoint", PERMISOS, ids=lambda e: e.__name__)
async def test_cada_endpoint_exige_estar_autenticado(endpoint):
    """La dependencia de rol se apoya en ``obtener_usuario_actual``, que responde 401 sin sesión."""
    dependencia = dependencia_de(endpoint)
    parametro = inspect.signature(dependencia).parameters["usuario"].default
    assert parametro.dependency is obtener_usuario_actual

    with pytest.raises(HTTPException) as error:
        await obtener_usuario_actual(None)
    assert error.value.status_code == 401


# ---------------------------------------------------- validaciones de entrada (422)


@pytest.mark.parametrize(
    "datos",
    [
        {"items": []},
        {},
        {"items": [{"repuesto_id": 0, "cantidad_solicitada": 1}]},
        {"items": [{"repuesto_id": 1, "cantidad_solicitada": 0}]},
        {"items": [{"repuesto_id": 1, "cantidad_solicitada": -3}]},
        {"urgencia": "inmediata", "items": [{"repuesto_id": 1, "cantidad_solicitada": 1}]},
    ],
    ids=["sin_partidas", "sin_items", "repuesto_cero", "cantidad_cero", "cantidad_negativa", "urgencia_invalida"],
)
def test_crear_pedido_con_datos_invalidos_no_valida(datos):
    with pytest.raises(ValidationError):
        PedidoCompraCreateDto.model_validate(datos)


@pytest.mark.parametrize("motivo", [None, ""])
def test_cancelar_sin_motivo_no_valida(motivo):
    datos = {} if motivo is None else {"motivo": motivo}
    with pytest.raises(ValidationError):
        CancelarPedidoCompraDto.model_validate(datos)


@pytest.mark.parametrize("usuario_id", [0, -1, "abc"])
def test_asignar_con_responsable_invalido_no_valida(usuario_id):
    with pytest.raises(ValidationError):
        AsignarPedidoCompraDto.model_validate({"asignado_a_usuario_id": usuario_id})


@pytest.mark.parametrize(
    "datos",
    [
        {"items": []},
        {"items": [{"item_pedido_compra_id": 1, "ubicacion_id": 10, "cantidad": 0}]},
        {"items": [{"item_pedido_compra_id": 0, "ubicacion_id": 10, "cantidad": 1}]},
        {"items": [{"item_pedido_compra_id": 1, "ubicacion_id": 0, "cantidad": 1}]},
        {"delegada_a_usuario_id": 0, "items": [{"item_pedido_compra_id": 1, "ubicacion_id": 10, "cantidad": 1}]},
    ],
    ids=["sin_partidas", "cantidad_cero", "item_cero", "ubicacion_cero", "delegado_cero"],
)
def test_recepcion_con_datos_invalidos_no_valida(datos):
    with pytest.raises(ValidationError):
        RecepcionCompraCreateDto.model_validate(datos)


def test_filtrar_por_estado_inexistente_no_valida():
    adaptador = TypeAdapter(EstadoPedidoDto)
    for estado in ESTADOS:
        assert adaptador.validate_python(estado) == estado
    with pytest.raises(ValidationError):
        adaptador.validate_python("archivado")


@pytest.mark.parametrize(
    "parametro,invalido,valido",
    [("offset", -1, 0), ("limit", 0, 1), ("limit", 101, 100)],
)
def test_paginacion_del_listado_tiene_limites(parametro, invalido, valido):
    consulta = inspect.signature(router.listar_pedidos_compra).parameters[parametro].default
    adaptador = TypeAdapter(Annotated[int, *consulta.metadata])

    assert adaptador.validate_python(valido) == valido
    with pytest.raises(ValidationError):
        adaptador.validate_python(invalido)
