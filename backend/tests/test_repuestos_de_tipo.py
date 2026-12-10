"""EC-05: lista de repuestos asociada a un tipo de máquina.

Unitarias: DTOs, servicio con repositorio en memoria, rutas llamadas como funciones (404,
rollback), permisos sobre la dependencia de rol y sentencias compiladas.
"""

import importlib

import pytest
from pydantic import ValidationError

from db.db_models.catalogo import RepuestoDb, TipoMaquinaDb
from models.catalogo_mdl import (
    ActualizarRepuestosDeTipoDto,
    RepuestoDeTipoCreateDto,
    RepuestoDeTipoResponseDto,
    TipoMaquinaCreateDto,
)
from repositories.maquinas_repository import RepositorioMaquinas
from services.maquinas_service import ErrorTipoMaquina, ServicioMaquinas
from tests.dobles import ROLES, SesionFalsa, correr, roles_permitidos, ruta, sql

router = importlib.import_module("routers.maquinas_router")

LECTURA = {"empleado_mantenimiento", "encargado_mantenimiento", "gerencia_administracion"}
ESCRITURA = {"encargado_mantenimiento"}
RUTA_LISTA = "/api/v0/tipos-maquina/{tipo_id}/repuestos"


# ---------- DTOs ----------

def test_la_cantidad_minima_por_defecto_es_uno_y_el_tipo_se_crea_sin_lista():
    assert RepuestoDeTipoCreateDto(repuesto_id=1).cantidad_minima == 1
    assert TipoMaquinaCreateDto(nombre="Prensa").repuestos == []


@pytest.mark.parametrize("datos", [
    {"repuesto_id": 0}, {"repuesto_id": -1}, {"repuesto_id": 1, "cantidad_minima": 0},
    {"repuesto_id": 1, "cantidad_minima": -2}, {"cantidad_minima": 1},
])
def test_los_datos_de_un_repuesto_de_la_lista_invalidos_se_rechazan(datos):
    with pytest.raises(ValidationError):
        RepuestoDeTipoCreateDto(**datos)


def test_reemplazar_acepta_una_lista_vacia_pero_exige_el_campo():
    assert ActualizarRepuestosDeTipoDto(items=[]).items == []
    with pytest.raises(ValidationError):
        ActualizarRepuestosDeTipoDto()


# ---------- servicio ----------

class RepositorioFalso:
    def __init__(self, repuestos=(1, 2, 3), tipos=(5,)):
        self.repuestos = {i: RepuestoDb(id=i, codigo=f"R-{i}", nombre=f"Rep {i}") for i in repuestos}
        self.tipos = {i: TipoMaquinaDb(id=i, nombre=f"Tipo {i}") for i in tipos}
        self.listas: dict[int, list[dict]] = {}
        self.guardados = []
        self.sesion = SesionFalsa()

    async def obtener(self, modelo, identificador):
        return (self.repuestos if modelo is RepuestoDb else self.tipos).get(identificador)

    async def guardar(self, entidad):
        entidad.id = entidad.id or 100
        self.guardados.append(entidad)
        return entidad

    async def repuestos_de_tipo(self, tipo_id):
        return [(item["cantidad_minima"], self.repuestos[item["repuesto_id"]]) for item in self.listas.get(tipo_id, [])]

    async def reemplazar_repuestos_de_tipo(self, tipo_id, items):
        self.listas[tipo_id] = list(items)


def lista(*pares):
    return [{"repuesto_id": r, "cantidad_minima": c} for r, c in pares]


def test_crear_un_tipo_con_lista_guarda_el_tipo_y_sus_repuestos():
    repo = RepositorioFalso()
    tipo = correr(ServicioMaquinas(repo).crear_tipo({"nombre": "Prensa", "descripcion": None, "repuestos": lista((1, 2), (3, 1))}))
    assert tipo.nombre == "Prensa" and tipo.id == 100
    assert repo.listas[100] == lista((1, 2), (3, 1))


def test_crear_un_tipo_sin_lista_no_toca_la_tabla_de_repuestos():
    repo = RepositorioFalso()
    correr(ServicioMaquinas(repo).crear_tipo({"nombre": "Prensa", "descripcion": None, "repuestos": []}))
    assert repo.listas == {}
    assert len(repo.guardados) == 1


def test_crear_un_tipo_con_un_repuesto_inexistente_no_guarda_nada():
    repo = RepositorioFalso()
    with pytest.raises(ErrorTipoMaquina) as rechazo:
        correr(ServicioMaquinas(repo).crear_tipo({"nombre": "Prensa", "repuestos": lista((1, 1), (99, 1))}))
    assert (rechazo.value.codigo_http, rechazo.value.codigo) == (404, "repuesto_inexistente")
    assert repo.guardados == [] and repo.listas == {}


def test_un_repuesto_repetido_en_la_lista_se_rechaza_con_422():
    repo = RepositorioFalso()
    with pytest.raises(ErrorTipoMaquina) as rechazo:
        correr(ServicioMaquinas(repo).reemplazar_repuestos_de_tipo(5, lista((1, 1), (1, 4))))
    assert (rechazo.value.codigo_http, rechazo.value.codigo) == (422, "repuesto_duplicado")
    assert repo.listas == {}


def test_reemplazar_deja_exactamente_la_lista_recibida_con_el_formato_del_contrato():
    repo = RepositorioFalso()
    servicio = ServicioMaquinas(repo)
    correr(servicio.reemplazar_repuestos_de_tipo(5, lista((1, 1), (2, 3))))
    pagina = correr(servicio.reemplazar_repuestos_de_tipo(5, lista((3, 7))))
    assert [(i["repuesto"].id, i["cantidad_minima"]) for i in pagina["items"]] == [(3, 7)]
    assert (pagina["total"], pagina["offset"]) == (1, 0)
    RepuestoDeTipoResponseDto.model_validate(pagina["items"][0])


def test_reemplazar_con_una_lista_vacia_deja_el_tipo_sin_repuestos():
    repo = RepositorioFalso()
    servicio = ServicioMaquinas(repo)
    correr(servicio.reemplazar_repuestos_de_tipo(5, lista((1, 1))))
    pagina = correr(servicio.reemplazar_repuestos_de_tipo(5, []))
    assert pagina["items"] == [] and pagina["total"] == 0 and pagina["limit"] >= 1


# ---------- rutas ----------

def test_listar_y_reemplazar_responden_404_si_el_tipo_no_existe():
    repo = RepositorioFalso(tipos=())
    servicio = ServicioMaquinas(repo)
    for respuesta in (
        correr(router.listar_repuestos_de_tipo(5, usuario=None, servicio=servicio)),
        correr(router.reemplazar_repuestos_de_tipo(
            5, ActualizarRepuestosDeTipoDto(items=[]), usuario=None, servicio=servicio)),
    ):
        assert respuesta.status_code == 404
        assert b"tipo_inexistente" in respuesta.body
    assert repo.listas == {}


def test_un_reemplazo_rechazado_hace_rollback_y_responde_el_error_del_servicio():
    repo = RepositorioFalso()
    respuesta = correr(router.reemplazar_repuestos_de_tipo(
        5, ActualizarRepuestosDeTipoDto(items=[RepuestoDeTipoCreateDto(repuesto_id=99)]),
        usuario=None, servicio=ServicioMaquinas(repo)))
    assert respuesta.status_code == 404 and b"repuesto_inexistente" in respuesta.body
    assert repo.sesion.rollback_hecho


def test_crear_tipo_con_un_repuesto_inexistente_responde_404_y_hace_rollback():
    repo = RepositorioFalso()
    respuesta = correr(router.crear_tipo(
        TipoMaquinaCreateDto(nombre="Prensa", repuestos=[RepuestoDeTipoCreateDto(repuesto_id=99)]),
        usuario=None, servicio=ServicioMaquinas(repo)))
    assert respuesta.status_code == 404
    assert repo.sesion.rollback_hecho and repo.guardados == []


def test_los_permisos_de_la_lista_de_repuestos_del_tipo():
    assert roles_permitidos(ruta(router.router, "GET", RUTA_LISTA)) == LECTURA
    assert roles_permitidos(ruta(router.router, "PUT", RUTA_LISTA)) == ESCRITURA
    assert roles_permitidos(ruta(router.router, "POST", "/api/v0/tipos-maquina")) == ESCRITURA
    assert "operario_maquina" in set(ROLES) - LECTURA


# ---------- consultas ----------

def test_la_consulta_trae_la_lista_del_tipo_ordenada_por_codigo_de_repuesto():
    sesion = SesionFalsa()
    correr(RepositorioMaquinas(sesion).repuestos_de_tipo(5))
    texto, parametros = sql(sesion.sentencias[0])
    assert "JOIN repuestos ON repuestos.id = tipos_maquina_x_repuestos.repuesto_id" in texto
    assert "tipos_maquina_x_repuestos.tipo_maquina_id = " in texto
    assert "ORDER BY repuestos.codigo" in texto
    assert 5 in parametros.values()


def test_reemplazar_borra_primero_la_lista_del_tipo_y_despues_agrega_la_nueva():
    sesion = SesionFalsa()
    correr(RepositorioMaquinas(sesion).reemplazar_repuestos_de_tipo(5, lista((1, 2), (3, 1))))
    texto, parametros = sql(sesion.sentencias[0])
    assert texto.startswith("DELETE FROM tipos_maquina_x_repuestos WHERE tipos_maquina_x_repuestos.tipo_maquina_id = ")
    assert 5 in parametros.values()
    assert [(f.tipo_maquina_id, f.repuesto_id, f.cantidad_minima) for f in sesion.agregados] == [(5, 1, 2), (5, 3, 1)]
