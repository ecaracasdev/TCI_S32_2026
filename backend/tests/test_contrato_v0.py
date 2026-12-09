"""#93: el contrato v0 y el backend real no pueden divergir, y /docs tiene que estar publicado.

Pruebas unitarias: las rutas del backend se leen de los routers registrados, sin levantar
la app ni la base, y la publicación de /docs se verifica sobre el middleware JWT.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from autenticacion_middleware import AutenticacionJWTMiddleware
from openapi_v0 import app as app_contrato
from routers import routers
from tests.dobles import correr
from utils import load_config

ARCHIVO_CONTRATO = Path(__file__).parents[2] / "docs" / "spec" / "openapi-v0.json"


def operaciones(esquema: dict, prefijo: str = "/api/v0") -> set[tuple[str, str]]:
    return {
        (metodo.upper(), ruta)
        for ruta, metodos in esquema["paths"].items()
        if ruta.startswith(prefijo)
        for metodo in metodos
    }


# Rutas que el contrato declara y el backend todavía no implementa. Es una deuda explícita:
# al implementar una, se borra de acá; una ruta nueva que falte en el backend hace fallar el test.
PENDIENTES_DE_IMPLEMENTAR = {
    ("GET", "/api/v0/auth/me"),
    ("GET", "/api/v0/repuestos/{repuesto_id}/stock"),
    ("GET", "/api/v0/stock/movimientos"),
}


@pytest.fixture(scope="module")
def backend() -> set[tuple[str, str]]:
    """Operaciones de todos los routers que registra create_app, sin lifespan ni base."""
    app = FastAPI()
    for router in routers:
        app.include_router(router)
    return operaciones(app.openapi())


def test_toda_ruta_del_contrato_existe_en_el_backend(backend):
    faltan = operaciones(app_contrato.openapi()) - backend - PENDIENTES_DE_IMPLEMENTAR
    assert not faltan, f"El contrato declara rutas que el backend no implementa: {sorted(faltan)}"


def test_los_pendientes_siguen_sin_implementar(backend):
    implementadas = PENDIENTES_DE_IMPLEMENTAR & backend
    assert not implementadas, f"Ya están implementadas, sacalas de PENDIENTES_DE_IMPLEMENTAR: {sorted(implementadas)}"


def test_el_backend_no_expone_rutas_fuera_del_contrato(backend):
    sobran = backend - operaciones(app_contrato.openapi())
    assert not sobran, f"El backend expone rutas que el contrato no declara: {sorted(sobran)}"


def test_el_json_publicado_coincide_con_el_contrato_generado():
    publicado = json.loads(ARCHIVO_CONTRATO.read_text(encoding="utf-8"))
    assert operaciones(publicado) == operaciones(app_contrato.openapi()), (
        "docs/spec/openapi-v0.json está desactualizado: ejecutá `uv run export_openapi_v0.py`."
    )


@pytest.mark.parametrize("camino", ["/docs", "/openapi.json"])
def test_docs_y_openapi_no_exigen_token(camino):
    base = load_config(reload=True)
    configuracion = base.model_copy(update={
        "auth": base.auth.model_copy(update={"JWT": base.auth.JWT.model_copy(update={"HABILITADO": True})}),
        "secrets": base.secrets.model_copy(update={"CLAVE_JWT": "x" * 64}),
    })
    middleware = AutenticacionJWTMiddleware(app=None, configuracion=configuracion)
    pedido = SimpleNamespace(method="GET", url=SimpleNamespace(path=camino), headers={}, state=SimpleNamespace())

    async def siguiente(_request):
        return "publicado"

    try:
        assert correr(middleware.dispatch(pedido, siguiente)) == "publicado"
    finally:
        load_config(reload=True)
