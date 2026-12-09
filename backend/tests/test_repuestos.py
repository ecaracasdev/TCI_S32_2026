"""Pruebas unitarias de repuestos, ubicaciones y autenticación de la API.

Sin base de datos ni HTTP: el servicio usa un repositorio en memoria, las rutas se llaman
como funciones, las consultas se verifican compiladas y el middleware JWT se prueba con una
solicitud falsa.
"""

import importlib
import json
from collections import defaultdict
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from autenticacion_jwt import crear_token_jwt
from autenticacion_middleware import AutenticacionJWTMiddleware
from autorizacion_roles import obtener_usuario_actual, obtener_usuario_actual_opcional
from db.db_models.catalogo import RepuestoDb, RepuestoXUbicacionDb, UbicacionDb
from models.catalogo_mdl import RepuestoCreateDto, RepuestoUpdateDto, UbicacionCreateDto
from repositories.repuestos_repository import RepositorioRepuestos
from services.repuestos_service import ServicioRepuestos
from tests.dobles import SesionFalsa, correr, roles_permitidos, ruta, sql, usuario
from utils import load_config

repuestos_router = importlib.import_module("routers.repuestos_router")

LECTURA = {"empleado_mantenimiento", "encargado_mantenimiento", "gerencia_administracion"}
ESCRITURA = {"empleado_mantenimiento", "encargado_mantenimiento"}


class RepositorioEnMemoria:
    def __init__(self):
        self.repuestos: dict[int, RepuestoDb] = {}
        self.ubicaciones = {1: UbicacionDb(id=1, codigo="A-03-12"), 2: UbicacionDb(id=2, codigo="B-01-04")}
        self.existencias: list[RepuestoXUbicacionDb] = []
        self.sesion = SesionFalsa()
        self.falla_al_guardar = False

    async def guardar(self, entidad):
        if self.falla_al_guardar:
            raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed"))
        if isinstance(entidad, RepuestoDb) and entidad.id is None:
            entidad.id = len(self.repuestos) + 1
            self.repuestos[entidad.id] = entidad
        if isinstance(entidad, UbicacionDb) and entidad.id is None:
            entidad.id = len(self.ubicaciones) + 1
        return entidad

    async def obtener_repuesto(self, repuesto_id):
        return self.repuestos.get(repuesto_id)

    async def obtener_repuesto_por_codigo(self, codigo):
        return next((r for r in self.repuestos.values() if r.codigo == codigo), None)

    async def listar_repuestos(self, desplazamiento, limite, buscar):
        todos = sorted(self.repuestos.values(), key=lambda r: r.id)
        return todos[desplazamiento:desplazamiento + limite], len(todos)

    async def stock_por_repuesto(self, repuesto_ids):
        stock = defaultdict(list)
        for existencia in self.existencias:
            if existencia.repuesto_id in repuesto_ids:
                stock[existencia.repuesto_id].append((existencia, self.ubicaciones[existencia.ubicacion_id]))
        return stock

    async def listar_ubicaciones(self, desplazamiento, limite):
        return list(self.ubicaciones.values()), len(self.ubicaciones)


def preparar():
    repositorio = RepositorioEnMemoria()
    return repositorio, ServicioRepuestos(repositorio)


def con_repuesto(repositorio, servicio, **datos):
    return correr(servicio.crear({"codigo": "REP-142", "nombre": "Rodamiento 6205", "descripcion": "Sellado",
                                  "stock_minimo": 5, **datos}))


def cuerpo(respuesta) -> dict:
    return json.loads(respuesta.body)


# --- Repuestos ------------------------------------------------------------------------------


def test_un_repuesto_nuevo_no_tiene_existencias():
    repositorio, servicio = preparar()

    creado = con_repuesto(repositorio, servicio)

    assert (creado.codigo, creado.activo, creado.stock) == ("REP-142", True, [])
    assert (creado.stock_fisico_total, creado.stock_reservado_total, creado.stock_disponible_total) == (0, 0, 0)


def test_el_detalle_suma_las_existencias_y_calcula_el_disponible():
    repositorio, servicio = preparar()
    creado = con_repuesto(repositorio, servicio)
    repositorio.existencias = [
        RepuestoXUbicacionDb(repuesto_id=creado.id, ubicacion_id=1, cantidad_fisica=7, cantidad_reservada=2),
        RepuestoXUbicacionDb(repuesto_id=creado.id, ubicacion_id=2, cantidad_fisica=3, cantidad_reservada=0),
    ]

    detalle = correr(servicio.serializar([repositorio.repuestos[creado.id]]))[0]

    assert [s.ubicacion.codigo for s in detalle.stock] == ["A-03-12", "B-01-04"]
    assert [s.cantidad_disponible for s in detalle.stock] == [5, 3]
    assert (detalle.stock_fisico_total, detalle.stock_reservado_total, detalle.stock_disponible_total) == (10, 2, 8)


def test_el_stock_de_cada_repuesto_se_ordena_por_codigo_de_ubicacion():
    sesion = SesionFalsa()

    correr(RepositorioRepuestos(sesion).stock_por_repuesto([1]))

    assert sql(sesion.sentencias[0])[0].endswith("ORDER BY ubicaciones.codigo")


def test_el_listado_pagina_y_devuelve_el_total():
    repositorio, servicio = preparar()
    con_repuesto(repositorio, servicio)
    con_repuesto(repositorio, servicio, codigo="REP-087", nombre="Filtro de aceite", descripcion=None, stock_minimo=0)

    pagina = correr(servicio.listar(0, 1, None))

    assert (pagina["total"], len(pagina["items"]), pagina["limit"], pagina["offset"]) == (2, 1, 1, 0)


def test_la_busqueda_filtra_por_nombre_descripcion_o_codigo_sin_distinguir_mayusculas():
    sesion = SesionFalsa()

    correr(RepositorioRepuestos(sesion).listar_repuestos(0, 1, "  Filtro "))

    for sentencia in sesion.sentencias:
        texto, parametros = sql(sentencia)
        assert "repuestos.nombre ILIKE" in texto
        assert "repuestos.descripcion ILIKE" in texto
        assert "repuestos.codigo ILIKE" in texto
        assert set(v for k, v in parametros.items() if k.startswith(("nombre", "descripcion", "codigo"))) == {"%Filtro%"}


def test_sin_busqueda_no_filtra():
    sesion = SesionFalsa()

    correr(RepositorioRepuestos(sesion).listar_repuestos(0, 50, "   "))

    assert all("WHERE" not in sql(sentencia)[0] for sentencia in sesion.sentencias)


def test_actualizar_aplica_solo_los_campos_enviados_y_marca_la_fecha():
    repositorio, servicio = preparar()
    creado = con_repuesto(repositorio, servicio)

    editado = correr(servicio.actualizar(repositorio.repuestos[creado.id], {"stock_minimo": 9, "activo": False}))

    assert (editado.stock_minimo, editado.activo, editado.nombre) == (9, False, "Rodamiento 6205")
    assert editado.actualizado_en is not None


def test_un_campo_obligatorio_en_nulo_se_rechaza_sin_guardar():
    repositorio, servicio = preparar()
    creado = con_repuesto(repositorio, servicio)

    respuesta = correr(repuestos_router.actualizar_repuesto(
        repuesto_id=creado.id, datos=RepuestoUpdateDto(nombre=None), usuario=usuario(), servicio=servicio
    ))

    assert (respuesta.status_code, cuerpo(respuesta)["codigo"]) == (422, "valor_invalido")
    assert repositorio.repuestos[creado.id].nombre == "Rodamiento 6205"


@pytest.mark.parametrize("operacion", ["crear", "actualizar"])
def test_codigo_duplicado_responde_409_y_deshace(operacion):
    repositorio, servicio = preparar()
    creado = con_repuesto(repositorio, servicio)
    repositorio.falla_al_guardar = True

    if operacion == "crear":
        respuesta = correr(repuestos_router.crear_repuesto(
            datos=RepuestoCreateDto(codigo="REP-142", nombre="Otro", stock_minimo=0), usuario=usuario(), servicio=servicio
        ))
    else:
        respuesta = correr(repuestos_router.actualizar_repuesto(
            repuesto_id=creado.id, datos=RepuestoUpdateDto(codigo="REP-142"), usuario=usuario(), servicio=servicio
        ))

    assert (respuesta.status_code, cuerpo(respuesta)["codigo"]) == (409, "duplicado")
    assert repositorio.sesion.rollback_hecho


def test_repuesto_inexistente_responde_404():
    repositorio, servicio = preparar()
    con_repuesto(repositorio, servicio)

    respuestas = [
        correr(repuestos_router.buscar_repuesto_por_codigo(codigo="NO-EXISTE", usuario=usuario(), servicio=servicio)),
        correr(repuestos_router.obtener_repuesto(repuesto_id=999, usuario=usuario(), servicio=servicio)),
        correr(repuestos_router.actualizar_repuesto(
            repuesto_id=999, datos=RepuestoUpdateDto(nombre="x"), usuario=usuario(), servicio=servicio)),
    ]

    assert [(r.status_code, cuerpo(r)["codigo"]) for r in respuestas] == [(404, "repuesto_inexistente")] * 3
    encontrado = correr(repuestos_router.buscar_repuesto_por_codigo(codigo="REP-142", usuario=usuario(), servicio=servicio))
    assert encontrado.id == 1


# --- Ubicaciones ----------------------------------------------------------------------------


def test_crear_ubicacion_activa_y_rechazar_codigo_duplicado():
    repositorio, servicio = preparar()

    creada = correr(repuestos_router.crear_ubicacion(
        datos=UbicacionCreateDto(codigo="C-02-11", descripcion="Estante C"), usuario=usuario(), servicio=servicio
    ))
    assert (creada.codigo, creada.activo) == ("C-02-11", True)

    repositorio.falla_al_guardar = True
    duplicada = correr(repuestos_router.crear_ubicacion(
        datos=UbicacionCreateDto(codigo="C-02-11"), usuario=usuario(), servicio=servicio
    ))
    assert (duplicada.status_code, cuerpo(duplicada)["codigo"]) == (409, "duplicado")
    assert repositorio.sesion.rollback_hecho


def test_listar_ubicaciones_devuelve_la_pagina():
    _, servicio = preparar()

    pagina = correr(repuestos_router.listar_ubicaciones(offset=0, limit=50, usuario=usuario(), servicio=servicio))

    assert (pagina["total"], [u.codigo for u in pagina["items"]]) == (2, ["A-03-12", "B-01-04"])


# --- Permisos y autenticación ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("metodo", "camino", "permitidos"),
    [
        ("GET", "/api/v0/repuestos", LECTURA),
        ("GET", "/api/v0/repuestos/{repuesto_id}", LECTURA),
        ("GET", "/api/v0/repuestos/codigo/{codigo}", LECTURA),
        ("GET", "/api/v0/ubicaciones", LECTURA),
        ("POST", "/api/v0/repuestos", {"encargado_mantenimiento"}),
        ("PATCH", "/api/v0/repuestos/{repuesto_id}", ESCRITURA),
        ("POST", "/api/v0/ubicaciones", ESCRITURA),
    ],
)
def test_permisos_por_ruta(metodo, camino, permitidos):
    assert roles_permitidos(ruta(repuestos_router.router, metodo, camino)) == permitidos


def test_sin_usuario_autenticado_responde_401():
    with pytest.raises(HTTPException) as rechazo:
        correr(obtener_usuario_actual(usuario=None))
    assert rechazo.value.status_code == 401


@pytest.fixture
def configuracion_jwt():
    base = load_config(reload=True)
    yield base.model_copy(update={
        "auth": base.auth.model_copy(update={"JWT": base.auth.JWT.model_copy(update={"HABILITADO": True})}),
        "secrets": base.secrets.model_copy(update={"CLAVE_JWT": "x" * 64}),
    })
    load_config(reload=True)


def solicitud(camino: str, token: str | None = None):
    return SimpleNamespace(
        method="GET", url=SimpleNamespace(path=camino), state=SimpleNamespace(),
        headers={"Authorization": f"Bearer {token}"} if token else {},
    )


def test_sin_token_la_api_responde_401_no_autorizado(configuracion_jwt):
    middleware = AutenticacionJWTMiddleware(app=None, configuracion=configuracion_jwt)
    siguiente = []

    async def llamar_siguiente(request):
        siguiente.append(request)

    respuesta = correr(middleware.dispatch(solicitud("/api/v0/ubicaciones"), llamar_siguiente))

    assert (respuesta.status_code, cuerpo(respuesta)["codigo"]) == (401, "no_autorizado")
    assert siguiente == []


def test_con_token_valido_se_guarda_solo_el_id_del_usuario(configuracion_jwt):
    middleware = AutenticacionJWTMiddleware(app=None, configuracion=configuracion_jwt)
    token, _ = crear_token_jwt(configuracion_jwt, 1, roles=["empleado_mantenimiento"])
    pedido = solicitud("/api/v0/ubicaciones", token)

    async def llamar_siguiente(request):
        return "siguiente"

    assert correr(middleware.dispatch(pedido, llamar_siguiente)) == "siguiente"
    assert vars(pedido.state) == {"usuario_id": 1}


class SesionDeUsuarios:
    def __init__(self, encontrado):
        self.encontrado = encontrado

    async def execute(self, sentencia):
        return SimpleNamespace(scalar_one_or_none=lambda: self.encontrado)


def test_los_roles_se_leen_de_la_base_en_cada_solicitud_y_no_del_token():
    pedido = SimpleNamespace(state=SimpleNamespace(usuario_id=1), headers={})
    sin_roles = usuario(id=1)
    escritura = repuestos_router.escritura

    leido = correr(obtener_usuario_actual_opcional(request=pedido, sesion=SesionDeUsuarios(sin_roles)))

    assert leido is sin_roles
    with pytest.raises(HTTPException) as rechazo:
        correr(escritura(usuario=leido))
    assert rechazo.value.status_code == 403


def test_si_el_usuario_del_token_ya_no_existe_responde_401():
    pedido = SimpleNamespace(state=SimpleNamespace(usuario_id=1), headers={})

    with pytest.raises(HTTPException) as rechazo:
        correr(obtener_usuario_actual_opcional(request=pedido, sesion=SesionDeUsuarios(None)))

    assert rechazo.value.status_code == 401
