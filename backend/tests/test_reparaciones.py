"""Pruebas unitarias del CUN-01: tomar una incidencia, registrar repuestos usados (RN-01) y resolverla.

Sin base de datos ni HTTP: el servicio usa un repositorio en memoria, las rutas se llaman
como funciones y RN-01 / RN-02, que viven en SQL, se verifican sobre la sentencia compilada.
"""

import importlib
import json

import pytest
from pydantic import ValidationError

from db.db_models.catalogo import RepuestoDb, RepuestoXUbicacionDb
from db.db_models.incidencias import IncidenciaDb, InformeResolucionDb, ReparacionDb, UsoRepuestoReparacionDb
from db.db_models.stock import MovimientoStockDb
from models.incidencia_mdl import InformeResolucionCreateDto, UsoRepuestoCreateDto
from repositories.reparaciones_repository import RepositorioReparaciones
from repositories.stock_repository import RepositorioStock
from services.reparaciones_service import ErrorReparacion, ServicioReparaciones
from tests.dobles import SesionFalsa, correr, roles_permitidos, ruta, sql, usuario

reparaciones_router = importlib.import_module("routers.reparaciones_router")

EMPLEADO = 2


class RepositorioEnMemoria:
    """Incidencias, reparaciones y existencias; descontar aplica la condición de RN-01."""

    def __init__(self, existencias: dict[tuple[int, int], tuple[int, int]] | None = None):
        self.existencias = {
            clave: RepuestoXUbicacionDb(repuesto_id=clave[0], ubicacion_id=clave[1], cantidad_fisica=f, cantidad_reservada=r)
            for clave, (f, r) in (existencias or {(1, 1): (5, 0), (1, 2): (3, 0), (2, 1): (4, 3)}).items()
        }
        self.repuestos = {n: RepuestoDb(id=n, codigo=f"REP-{n}", nombre=f"Repuesto {n}") for n in (1, 2, 3)}
        self.incidencias = {
            n: IncidenciaDb(id=n, maquina_id=1, reportada_por_usuario_id=1, descripcion="Pierde aceite.", estado=estado, turno="tarde")
            for n, estado in ((1, "reportada"), (2, "en_triage"), (3, "resuelta"))
        }
        self.reparaciones: dict[int, ReparacionDb] = {}
        self.usos: list[UsoRepuestoReparacionDb] = []
        self.informes: list[InformeResolucionDb] = []
        self.movimientos: list[MovimientoStockDb] = []
        self.sesion = SesionFalsa()

    def stock(self, repuesto_id: int, ubicacion_id: int) -> tuple[int, int]:
        existencia = self.existencias[repuesto_id, ubicacion_id]
        return existencia.cantidad_fisica, existencia.cantidad_reservada

    async def obtener_incidencia(self, incidencia_id):
        return self.incidencias.get(incidencia_id)

    async def obtener_reparacion(self, reparacion_id):
        return self.reparaciones.get(reparacion_id)

    async def reparacion_de_incidencia(self, incidencia_id):
        return next((r for r in self.reparaciones.values() if r.incidencia_id == incidencia_id), None)

    async def obtener_repuesto(self, repuesto_id):
        return self.repuestos.get(repuesto_id)

    async def existencias_del_repuesto(self, repuesto_id):
        propias = [e for (r, _), e in self.existencias.items() if r == repuesto_id]
        return sorted(propias, key=lambda e: (-(e.cantidad_fisica - e.cantidad_reservada), e.ubicacion_id))

    async def descontar(self, repuesto_id, ubicacion_id, cantidad):
        existencia = self.existencias.get((repuesto_id, ubicacion_id))
        if existencia is None or existencia.cantidad_fisica - existencia.cantidad_reservada < cantidad:
            return False
        existencia.cantidad_fisica -= cantidad
        return True

    async def uso_de(self, reparacion_id, repuesto_id):
        return next((u for u in self.usos if (u.reparacion_id, u.repuesto_id) == (reparacion_id, repuesto_id)), None)

    async def usos_de(self, reparacion_id):
        return [(u, self.repuestos[u.repuesto_id]) for u in self.usos if u.reparacion_id == reparacion_id]

    async def informe_de(self, reparacion_id):
        return next((i for i in self.informes if i.reparacion_id == reparacion_id), None)

    async def guardar(self, entidad):
        destino = {
            ReparacionDb: None, UsoRepuestoReparacionDb: self.usos,
            InformeResolucionDb: self.informes, MovimientoStockDb: self.movimientos,
        }
        if isinstance(entidad, ReparacionDb) and entidad.id is None:
            entidad.id = len(self.reparaciones) + 1
            self.reparaciones[entidad.id] = entidad
        elif type(entidad) in destino and destino[type(entidad)] is not None and entidad not in destino[type(entidad)]:
            entidad.id = len(destino[type(entidad)]) + 1
            destino[type(entidad)].append(entidad)
        return entidad


def preparar(existencias=None):
    repositorio = RepositorioEnMemoria(existencias)
    return repositorio, ServicioReparaciones(repositorio)


def tomada(incidencia_id: int = 1):
    repositorio, servicio = preparar()
    reparacion = correr(servicio.tomar(repositorio.incidencias[incidencia_id], EMPLEADO))
    return repositorio, servicio, repositorio.reparaciones[reparacion.id]


def cuerpo(respuesta) -> dict:
    return json.loads(respuesta.body)


# --- CUN-01: tomar, usar y resolver ---------------------------------------------------------


@pytest.mark.parametrize("incidencia_id", [1, 2])
def test_cun01_tomar_crea_la_reparacion_y_pone_la_incidencia_en_reparacion(incidencia_id):
    repositorio, servicio = preparar()

    reparacion = correr(servicio.tomar(repositorio.incidencias[incidencia_id], EMPLEADO))

    assert (reparacion.estado, reparacion.empleado_id, reparacion.usos) == ("en_curso", EMPLEADO, [])
    assert reparacion.iniciada_en is not None
    assert repositorio.incidencias[incidencia_id].estado == "en_reparacion"


def test_cun01_sin_ubicacion_descuenta_de_la_de_mayor_disponible():
    repositorio, servicio, reparacion = tomada()

    uso = correr(servicio.registrar_uso(reparacion, {"repuesto_id": 1, "cantidad": 2}, EMPLEADO))

    assert (uso.repuesto.codigo, uso.cantidad, uso.usada_por_usuario_id) == ("REP-1", 2, EMPLEADO)
    assert repositorio.stock(1, 1) == (3, 0)
    assert repositorio.stock(1, 2) == (3, 0)


def test_cun01_el_mismo_repuesto_suma_a_la_linea_y_cada_uso_deja_su_movimiento():
    repositorio, servicio, reparacion = tomada()

    primero = correr(servicio.registrar_uso(reparacion, {"repuesto_id": 1, "cantidad": 2}, EMPLEADO))
    segundo = correr(servicio.registrar_uso(reparacion, {"repuesto_id": 1, "cantidad": 1, "ubicacion_id": 2}, EMPLEADO))

    assert segundo.id == primero.id and segundo.cantidad == 3
    assert repositorio.stock(1, 2) == (2, 0)
    assert [
        (m.tipo_movimiento, m.ubicacion_id, m.cantidad, m.variacion_fisica, m.variacion_reservada, m.uso_repuesto_reparacion_id)
        for m in repositorio.movimientos
    ] == [("consumo", 1, 2, -2, 0, primero.id), ("consumo", 2, 1, -1, 0, primero.id)]


def test_cun01_el_informe_completa_la_reparacion_y_resuelve_la_incidencia():
    repositorio, servicio, reparacion = tomada()

    informe = correr(servicio.finalizar(reparacion, "Se cambió el retén.", EMPLEADO))

    assert informe.resumen == "Se cambió el retén."
    assert (reparacion.estado, reparacion.completada_en is not None) == ("completada", True)
    incidencia = repositorio.incidencias[1]
    assert (incidencia.estado, incidencia.resuelta_en is not None) == ("resuelta", True)
    detalle = correr(servicio.serializar(reparacion))
    assert detalle.informe_resolucion.id == informe.id


def test_cun01_una_reparacion_terminada_no_admite_usos_ni_otro_informe():
    repositorio, servicio, reparacion = tomada()
    correr(servicio.finalizar(reparacion, "Listo.", EMPLEADO))

    for operacion in (
        servicio.registrar_uso(reparacion, {"repuesto_id": 1, "cantidad": 1}, EMPLEADO),
        servicio.finalizar(reparacion, "Otra vez.", EMPLEADO),
    ):
        with pytest.raises(ErrorReparacion) as rechazo:
            correr(operacion)
        assert (rechazo.value.codigo_http, rechazo.value.codigo) == (409, "reparacion_no_en_curso")
    assert (repositorio.stock(1, 1), repositorio.stock(1, 2)) == ((5, 0), (3, 0))


# --- RN-01: stock insuficiente y reservado --------------------------------------------------


@pytest.mark.parametrize(
    ("pedido", "descripcion"),
    [
        ({"repuesto_id": 1, "cantidad": 6}, "8 en total, pero ninguna ubicación sola llega a 6"),
        ({"repuesto_id": 3, "cantidad": 1}, "repuesto sin existencias"),
        ({"repuesto_id": 2, "cantidad": 2}, "4 físicas con 3 reservadas: solo 1 disponible"),
    ],
)
def test_rn01_stock_insuficiente_se_rechaza_sin_cambios(pedido, descripcion):
    repositorio, servicio, reparacion = tomada()

    with pytest.raises(ErrorReparacion) as rechazo:
        correr(servicio.registrar_uso(reparacion, pedido, EMPLEADO))

    assert (rechazo.value.codigo_http, rechazo.value.codigo) == (409, "stock_insuficiente"), descripcion
    assert repositorio.usos == [] and repositorio.movimientos == []
    assert (repositorio.stock(1, 1), repositorio.stock(1, 2), repositorio.stock(2, 1)) == ((5, 0), (3, 0), (4, 3))


def test_rn01_exactamente_lo_disponible_alcanza():
    repositorio, servicio, reparacion = tomada()

    correr(servicio.registrar_uso(reparacion, {"repuesto_id": 1, "cantidad": 5, "ubicacion_id": 1}, EMPLEADO))
    correr(servicio.registrar_uso(reparacion, {"repuesto_id": 2, "cantidad": 1}, EMPLEADO))

    assert repositorio.stock(1, 1) == (0, 0)
    assert repositorio.stock(2, 1) == (3, 3)


def test_rn01_la_sentencia_descuenta_solo_si_el_disponible_alcanza():
    sesion = SesionFalsa(filas_afectadas=0)

    descontado = correr(RepositorioReparaciones(sesion).descontar(1, 2, 3))

    texto, parametros = sql(sesion.sentencias[0])
    assert descontado is False
    assert "cantidad_fisica - repuestos_x_ubicaciones.cantidad_reservada >= %(param_1)s" in texto
    assert "SET cantidad_fisica=(repuestos_x_ubicaciones.cantidad_fisica - %(cantidad_fisica_1)s)" in texto
    assert "cantidad_reservada=" not in texto.split("WHERE")[0], "un uso no toca lo reservado"
    assert (parametros["param_1"], parametros["cantidad_fisica_1"]) == (3, 3)


def test_rn01_las_existencias_se_ordenan_por_mayor_disponible():
    sesion = SesionFalsa()

    correr(RepositorioReparaciones(sesion).existencias_del_repuesto(1))

    texto, _ = sql(sesion.sentencias[0])
    assert texto.endswith(
        "ORDER BY repuestos_x_ubicaciones.cantidad_fisica - repuestos_x_ubicaciones.cantidad_reservada DESC,"
        " repuestos_x_ubicaciones.ubicacion_id"
    )


def test_rn02_la_alerta_de_umbral_compara_disponible_con_el_minimo():
    sesion = SesionFalsa()

    correr(RepositorioStock(sesion).listar_alertas(0, 50))

    texto, _ = sql(sesion.sentencias[0])
    assert "sum(repuestos_x_ubicaciones.cantidad_fisica - repuestos_x_ubicaciones.cantidad_reservada)" in texto
    assert "<= repuestos.stock_minimo" in texto


# --- Errores del flujo ----------------------------------------------------------------------


def test_no_se_toma_una_incidencia_resuelta_ni_dos_veces_la_misma():
    repositorio, servicio = preparar()
    correr(servicio.tomar(repositorio.incidencias[1], EMPLEADO))

    for incidencia_id, codigo in ((3, "estado_invalido"), (1, "incidencia_ya_tomada")):
        with pytest.raises(ErrorReparacion) as rechazo:
            correr(servicio.tomar(repositorio.incidencias[incidencia_id], EMPLEADO))
        assert (rechazo.value.codigo_http, rechazo.value.codigo) == (409, codigo)
    assert len(repositorio.reparaciones) == 1


def test_repuesto_inexistente_al_registrar_uso():
    _, servicio, reparacion = tomada()

    with pytest.raises(ErrorReparacion) as rechazo:
        correr(servicio.registrar_uso(reparacion, {"repuesto_id": 999, "cantidad": 1}, EMPLEADO))

    assert (rechazo.value.codigo_http, rechazo.value.codigo) == (404, "repuesto_inexistente")


def test_el_router_deshace_los_cambios_cuando_el_servicio_rechaza():
    repositorio, servicio, reparacion = tomada()

    respuesta = correr(reparaciones_router.registrar_uso_repuesto(
        reparacion_id=reparacion.id, datos=UsoRepuestoCreateDto(repuesto_id=1, cantidad=6),
        usuario=usuario(id=EMPLEADO), servicio=servicio,
    ))

    assert (respuesta.status_code, cuerpo(respuesta)["codigo"]) == (409, "stock_insuficiente")
    assert repositorio.sesion.rollback_hecho


def test_inexistentes_responden_404():
    _, servicio = preparar()
    empleado = usuario(id=EMPLEADO)

    respuestas = {
        "incidencia": correr(reparaciones_router.tomar_incidencia(incidencia_id=999, usuario=empleado, servicio=servicio)),
        "consulta": correr(reparaciones_router.obtener_reparacion(reparacion_id=999, usuario=empleado, servicio=servicio)),
        "uso": correr(reparaciones_router.registrar_uso_repuesto(
            reparacion_id=999, datos=UsoRepuestoCreateDto(repuesto_id=1, cantidad=1), usuario=empleado, servicio=servicio)),
        "informe": correr(reparaciones_router.registrar_informe_resolucion(
            reparacion_id=999, datos=InformeResolucionCreateDto(resumen="x"), usuario=empleado, servicio=servicio)),
    }

    assert {clave: (r.status_code, cuerpo(r)["codigo"]) for clave, r in respuestas.items()} == {
        "incidencia": (404, "incidencia_inexistente"),
        "consulta": (404, "reparacion_inexistente"),
        "uso": (404, "reparacion_inexistente"),
        "informe": (404, "reparacion_inexistente"),
    }


@pytest.mark.parametrize("cantidad", [0, 1.5, -1])
def test_el_uso_exige_una_cantidad_entera_positiva(cantidad):
    with pytest.raises(ValidationError):
        UsoRepuestoCreateDto(repuesto_id=1, cantidad=cantidad)


def test_el_informe_exige_un_resumen():
    with pytest.raises(ValidationError):
        InformeResolucionCreateDto(resumen="")


# --- Permisos -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("metodo", "camino", "permitidos"),
    [
        ("POST", "/api/v0/incidencias/{incidencia_id}/reparacion", {"empleado_mantenimiento"}),
        ("POST", "/api/v0/reparaciones/{reparacion_id}/usos", {"empleado_mantenimiento"}),
        ("POST", "/api/v0/reparaciones/{reparacion_id}/informe", {"empleado_mantenimiento"}),
        ("GET", "/api/v0/reparaciones/{reparacion_id}",
         {"empleado_mantenimiento", "encargado_mantenimiento", "gerencia_administracion"}),
    ],
)
def test_permisos_por_ruta(metodo, camino, permitidos):
    assert roles_permitidos(ruta(reparaciones_router.router, metodo, camino)) == permitidos
