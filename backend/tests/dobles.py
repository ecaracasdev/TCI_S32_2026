"""Dobles y utilidades compartidas por los tests unitarios: sin base de datos ni HTTP."""

import asyncio
from collections import defaultdict
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from autorizacion_roles import obtener_usuario_actual

ROLES = (
    "operario_maquina",
    "empleado_mantenimiento",
    "encargado_mantenimiento",
    "gerencia_administracion",
)


def correr(corrutina):
    return asyncio.run(corrutina)


def usuario(*roles: str, id: int = 9) -> SimpleNamespace:
    """Usuario autenticado con los roles indicados, como lo devuelve la base."""
    return SimpleNamespace(id=id, roles=[SimpleNamespace(nombre=rol) for rol in roles])


def ruta(router, metodo: str, camino: str):
    """La ruta registrada en el router para ese método y camino."""
    for candidata in router.routes:
        if candidata.path == camino and metodo.upper() in candidata.methods:
            return candidata
    raise AssertionError(f"No existe {metodo} {camino}")


def dependencias(ruta_api) -> list:
    """Todas las funciones de las que depende la ruta, incluidas las anidadas."""
    pendientes, llamadas = list(ruta_api.dependant.dependencies), []
    while pendientes:
        dependencia = pendientes.pop()
        llamadas.append(dependencia.call)
        pendientes.extend(dependencia.dependencies)
    return llamadas


def roles_permitidos(ruta_api) -> set[str]:
    """Roles que pasan la dependencia de rol de la ruta (los demás reciben 403).

    Además verifica que la ruta exija usuario autenticado: sin token responde 401.
    """
    llamadas = dependencias(ruta_api)
    assert obtener_usuario_actual in llamadas, "la ruta no exige autenticación"
    de_rol = [llamada for llamada in llamadas if llamada.__qualname__ == "requiere_rol.<locals>.dependencia"]
    assert len(de_rol) == 1, "la ruta debe tener exactamente una dependencia de rol"
    permitidos = set()
    for rol in ROLES:
        try:
            correr(de_rol[0](usuario=usuario(rol)))
            permitidos.add(rol)
        except HTTPException as rechazo:
            assert rechazo.status_code == 403
    return permitidos


def sql(sentencia) -> tuple[str, dict]:
    """Sentencia compilada para PostgreSQL y sus parámetros, sin ejecutarla."""
    compilada = sentencia.compile(dialect=postgresql.dialect())
    return " ".join(str(compilada).split()), dict(compilada.params)


class _ResultadoVacio:
    def __iter__(self):
        return iter([])

    def all(self):
        return []


class SesionFalsa:
    """Sesión en memoria: registra sentencias, asigna IDs al hacer flush y marca el rollback."""

    def __init__(self, resultado_scalar=0, filas_afectadas=1):
        self.sentencias = []
        self.agregados = []
        self.resultado_scalar = resultado_scalar
        self.filas_afectadas = filas_afectadas
        self.rollback_hecho = False
        self.commit_hecho = False
        self._siguiente_id = defaultdict(int)

    async def execute(self, sentencia):
        self.sentencias.append(sentencia)
        return SimpleNamespace(rowcount=self.filas_afectadas, all=lambda: [], scalar_one=lambda: 0)

    async def scalar(self, sentencia):
        self.sentencias.append(sentencia)
        return self.resultado_scalar

    async def scalars(self, sentencia):
        self.sentencias.append(sentencia)
        return _ResultadoVacio()

    def add(self, entidad):
        if entidad not in self.agregados:
            self.agregados.append(entidad)

    def add_all(self, entidades):
        for entidad in entidades:
            self.add(entidad)

    async def flush(self):
        for entidad in self.agregados:
            if hasattr(entidad, "id") and getattr(entidad, "id", None) is None:
                tabla = type(entidad).__tablename__
                self._siguiente_id[tabla] += 1
                entidad.id = self._siguiente_id[tabla]

    async def refresh(self, entidad):
        return entidad

    async def rollback(self):
        self.rollback_hecho = True

    async def commit(self):
        self.commit_hecho = True

    def de_tipo(self, clase) -> list:
        return [entidad for entidad in self.agregados if isinstance(entidad, clase)]
