"""#93: el contrato v0 y el backend real no pueden divergir, y /docs tiene que estar publicado."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import create_app
from openapi_v0 import app as app_contrato
from utils import load_config, update_config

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


@pytest.fixture
def backend(tmp_path):
    configuracion = load_config(reload=True)
    jwt = configuracion.auth.JWT.model_copy(update={"HABILITADO": True})
    app = create_app(
        cfg=update_config(
            {
                "database": {"DB_NAME": (tmp_path / "contrato.sqlite3").as_posix()},
                "auth": configuracion.auth.model_copy(update={"JWT": jwt}),
                "secrets": {"CLAVE_JWT": "x" * 64},
            }
        )
    )
    yield app
    load_config(reload=True)


def test_toda_ruta_del_contrato_existe_en_el_backend(backend):
    faltan = operaciones(app_contrato.openapi()) - operaciones(backend.openapi()) - PENDIENTES_DE_IMPLEMENTAR
    assert not faltan, f"El contrato declara rutas que el backend no implementa: {sorted(faltan)}"


def test_los_pendientes_siguen_sin_implementar(backend):
    implementadas = PENDIENTES_DE_IMPLEMENTAR & operaciones(backend.openapi())
    assert not implementadas, f"Ya están implementadas, sacalas de PENDIENTES_DE_IMPLEMENTAR: {sorted(implementadas)}"


def test_el_backend_no_expone_rutas_fuera_del_contrato(backend):
    sobran = operaciones(backend.openapi()) - operaciones(app_contrato.openapi())
    assert not sobran, f"El backend expone rutas que el contrato no declara: {sorted(sobran)}"


def test_el_json_publicado_coincide_con_el_contrato_generado():
    publicado = json.loads(ARCHIVO_CONTRATO.read_text(encoding="utf-8"))
    assert operaciones(publicado) == operaciones(app_contrato.openapi()), (
        "docs/spec/openapi-v0.json está desactualizado: ejecutá `uv run export_openapi_v0.py`."
    )


def test_docs_y_openapi_responden_200_sin_token(backend):
    with TestClient(backend) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/openapi.json").status_code == 200
