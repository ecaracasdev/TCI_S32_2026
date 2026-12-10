"""EC-05: lista de repuestos asociada a un tipo de máquina.

Unitarias: DTOs, servicio con repositorio en memoria, rutas llamadas como funciones (404,
rollback), permisos sobre la dependencia de rol y sentencias compiladas. Una prueba con la
base real de SQLite verifica el recorrido: crear el tipo con su lista, leerla, reemplazarla,
que un reemplazo inválido no cambie nada y que sobreviva a reiniciar la aplicación.
"""

import importlib
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import create_app
from autorizacion_roles import obtener_usuario_actual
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
from utils import load_config, update_config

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


# ---------- recorrido con la base ----------

@pytest.fixture(autouse=True)
def aislar_configuracion():
    load_config(reload=True)
    yield
    load_config(reload=True)


def con_rol(app, rol: str) -> None:
    app.dependency_overrides[obtener_usuario_actual] = lambda: SimpleNamespace(
        id=9, roles=[SimpleNamespace(nombre=rol)]
    )


def nueva_app(ruta_db):
    load_config(reload=True)
    app = create_app(cfg=update_config({"database": {"DB_NAME": ruta_db.as_posix()}}))
    con_rol(app, "encargado_mantenimiento")
    return app


def test_la_lista_se_crea_se_edita_y_sobrevive_a_reiniciar_la_aplicacion(tmp_path):
    ruta_db = tmp_path / "tipos.sqlite3"
    with TestClient(nueva_app(ruta_db)) as client:
        with sqlite3.connect(ruta_db) as db:
            db.execute("INSERT INTO repuestos (id, codigo, nombre, stock_minimo, activo) VALUES "
                       "(1, 'R-001', 'Rodamiento', 1, 1), (2, 'R-002', 'Correa', 1, 1), (3, 'R-003', 'Sello', 1, 1)")

        creado = client.post("/api/v0/tipos-maquina", json={
            "nombre": "Prensa", "repuestos": [{"repuesto_id": 2, "cantidad_minima": 4}, {"repuesto_id": 1}]})
        assert creado.status_code == 201, creado.text
        tipo_id = creado.json()["id"]
        assert "repuestos" not in creado.json()

        lista_creada = client.get(f"/api/v0/tipos-maquina/{tipo_id}/repuestos").json()
        assert [(i["repuesto"]["codigo"], i["cantidad_minima"]) for i in lista_creada["items"]] == [
            ("R-001", 1), ("R-002", 4)]
        assert lista_creada["total"] == 2

        # Una máquina nueva de ese tipo se crea sin tocar la lista.
        maquina = client.post("/api/v0/maquinas", json={"codigo": "MAQ-1", "tipo_maquina_id": tipo_id})
        assert maquina.status_code == 201, maquina.text

        reemplazo = client.put(f"/api/v0/tipos-maquina/{tipo_id}/repuestos", json={
            "items": [{"repuesto_id": 3, "cantidad_minima": 2}, {"repuesto_id": 1, "cantidad_minima": 5}]})
        assert reemplazo.status_code == 200, reemplazo.text
        assert [(i["repuesto"]["codigo"], i["cantidad_minima"]) for i in reemplazo.json()["items"]] == [
            ("R-001", 5), ("R-003", 2)]

        # Un reemplazo inválido no cambia nada.
        for cuerpo, codigo in (
            ({"items": [{"repuesto_id": 1}, {"repuesto_id": 99}]}, 404),
            ({"items": [{"repuesto_id": 1}, {"repuesto_id": 1}]}, 422),
            ({"items": [{"repuesto_id": 1, "cantidad_minima": 0}]}, 422),
        ):
            assert client.put(f"/api/v0/tipos-maquina/{tipo_id}/repuestos", json=cuerpo).status_code == codigo
        despues = client.get(f"/api/v0/tipos-maquina/{tipo_id}/repuestos").json()
        assert [(i["repuesto"]["codigo"], i["cantidad_minima"]) for i in despues["items"]] == [
            ("R-001", 5), ("R-003", 2)]

        # Un tipo con una lista inválida no se crea.
        assert client.post("/api/v0/tipos-maquina", json={"nombre": "Fallido", "repuestos": [{"repuesto_id": 99}]}
                           ).status_code == 404
        nombres = [t["nombre"] for t in client.get("/api/v0/tipos-maquina").json()["items"]]
        assert "Fallido" not in nombres

        assert client.get("/api/v0/tipos-maquina/999/repuestos").status_code == 404
        assert client.put("/api/v0/tipos-maquina/999/repuestos", json={"items": []}).status_code == 404

    # Reiniciar la aplicación: la lista se recupera de la base.
    with TestClient(nueva_app(ruta_db)) as client:
        recuperada = client.get(f"/api/v0/tipos-maquina/{tipo_id}/repuestos").json()
        assert [(i["repuesto"]["codigo"], i["cantidad_minima"]) for i in recuperada["items"]] == [
            ("R-001", 5), ("R-003", 2)]
        # Vaciar la lista también se guarda.
        assert client.put(f"/api/v0/tipos-maquina/{tipo_id}/repuestos", json={"items": []}).json()["items"] == []
        assert client.get(f"/api/v0/tipos-maquina/{tipo_id}/repuestos").json()["total"] == 0


def test_solo_el_encargado_modifica_la_lista_y_el_operario_no_la_ve(tmp_path):
    ruta_db = tmp_path / "permisos.sqlite3"
    app = nueva_app(ruta_db)
    with TestClient(app) as client:
        tipo_id = client.post("/api/v0/tipos-maquina", json={"nombre": "Prensa"}).json()["id"]
        url = f"/api/v0/tipos-maquina/{tipo_id}/repuestos"
        for rol, lee, escribe in (
            ("encargado_mantenimiento", 200, 200),
            ("empleado_mantenimiento", 200, 403),
            ("gerencia_administracion", 200, 403),
            ("operario_maquina", 403, 403),
        ):
            con_rol(app, rol)
            assert client.get(url).status_code == lee, rol
            assert client.put(url, json={"items": []}).status_code == escribe, rol
