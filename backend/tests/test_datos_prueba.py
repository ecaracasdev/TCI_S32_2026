"""Pruebas unitarias de los datos de prueba que carga datos_prueba.py.

Sin base de datos: la carga corre contra una sesión en memoria que asigna IDs al hacer
flush, y la coherencia (RN-06, reservas, claves foráneas) se verifica sobre los objetos
que se agregaron.
"""

from collections import Counter, defaultdict
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

import datos_prueba as modulo_datos_prueba
from datos_prueba import aplicacion as datos_prueba
from db.db_models import (
    FotoIncidenciaDb, IncidenciaDb, InformeResolucionDb, ItemReservaDb, MaquinaDb, MovimientoStockDb,
    PedidoCompraDb, RecepcionCompraDb, RepuestoDb, RepuestoXUbicacionDb, ReparacionDb, ReservaDb,
)
from dummy_db import paso_01_usuarios
from tests.dobles import SesionFalsa, correr, sql
from dummy_db.paso_02_catalogo import MAQUINAS, REPUESTOS
from dummy_db.paso_03_incidencias import INCIDENCIAS, REPARACIONES
from dummy_db.paso_04_compras import PEDIDOS_COMPRA
from dummy_db.paso_05_stock import RESERVAS


def test_config_solo_acepta_nombre_de_entorno():
    resultado = CliRunner().invoke(datos_prueba, ["--config", "config.dev.toml"])
    assert resultado.exit_code != 0
    assert "nombre de entorno" in resultado.output


def test_datos_dummy_tienen_referencias_y_cantidades_coherentes():
    maquinas = {fila[0] for fila in MAQUINAS}
    repuestos = {fila[0]: (fila[-2], fila[-1]) for fila in REPUESTOS}
    incidencias = {fila[0] for fila in INCIDENCIAS}
    assert len(maquinas) == len(MAQUINAS)
    assert len(repuestos) == len(REPUESTOS)
    assert len(incidencias) == len(INCIDENCIAS)
    assert all(fila[1] in maquinas for fila in INCIDENCIAS)
    assert all(fila[0] in incidencias for fila in REPARACIONES)
    for pedido in PEDIDOS_COMPRA:
        solicitados = dict(pedido[-2])
        recibidos = {}
        for _, items in pedido[-1]:
            for codigo, ubicacion, cantidad in items:
                assert codigo in solicitados
                assert repuestos[codigo][0] == ubicacion
                recibidos[codigo] = recibidos.get(codigo, 0) + cantidad
        assert all(cantidad <= solicitados[codigo] for codigo, cantidad in recibidos.items())
    reservados = {}
    for *_, items in RESERVAS:
        for codigo, ubicacion, cantidad in items:
            assert repuestos[codigo][0] == ubicacion
            reservados[codigo] = reservados.get(codigo, 0) + cantidad
    assert all(cantidad <= repuestos[codigo][1] for codigo, cantidad in reservados.items())




USUARIOS = {clave: numero for numero, (clave, *_) in enumerate(paso_01_usuarios.USUARIOS, start=1)}


@pytest.fixture(scope="module")
def cargados():
    """Corre la carga del dominio contra una sesión en memoria."""
    sesion = SesionFalsa()
    cantidades = correr(modulo_datos_prueba._cargar_dominio(sesion, USUARIOS))
    return sesion, cantidades


def test_carga_las_cantidades_esperadas(cargados):
    sesion, cantidades = cargados

    conteo = Counter(type(entidad) for entidad in sesion.agregados)
    assert {clase.__name__: conteo[clase] for clase in (
        MaquinaDb, RepuestoDb, IncidenciaDb, FotoIncidenciaDb, ReparacionDb, InformeResolucionDb,
        PedidoCompraDb, RecepcionCompraDb, ReservaDb,
    )} == {
        "MaquinaDb": 18, "RepuestoDb": 13, "IncidenciaDb": 19, "FotoIncidenciaDb": 3, "ReparacionDb": 10,
        "InformeResolucionDb": 3, "PedidoCompraDb": 9, "RecepcionCompraDb": 3, "ReservaDb": 3,
    }
    assert cantidades["reparaciones"] == 10


def test_estados_cubren_todos_los_casos_de_la_demo(cargados):
    sesion, _ = cargados

    assert Counter(r.estado for r in sesion.de_tipo(ReparacionDb)) == {"en_curso": 5, "pendiente_repuesto": 2, "completada": 3}
    assert len({i.estado for i in sesion.de_tipo(IncidenciaDb)}) == 5
    assert {p.estado for p in sesion.de_tipo(PedidoCompraDb)} == {
        "creado", "pendiente_revision", "pendiente_aprobacion", "confirmado",
        "cancelado", "pendiente_recepcion", "recibido",
    }


def test_cada_reparacion_es_coherente_con_su_incidencia(cargados):
    sesion, _ = cargados
    incidencias = {i.id: i for i in sesion.de_tipo(IncidenciaDb)}
    esperado = {"en_curso": "en_reparacion", "pendiente_repuesto": "pendiente_repuesto", "completada": "resuelta"}

    for reparacion in sesion.de_tipo(ReparacionDb):
        incidencia = incidencias[reparacion.incidencia_id]
        assert incidencia.estado == esperado[reparacion.estado]
        assert reparacion.iniciada_en >= incidencia.reportada_en
        assert reparacion.completada_en is None or reparacion.completada_en >= reparacion.iniciada_en


def test_rn06_el_stock_de_cada_ubicacion_es_la_suma_de_sus_movimientos(cargados):
    sesion, _ = cargados
    variaciones = defaultdict(lambda: [0, 0])
    for movimiento in sesion.de_tipo(MovimientoStockDb):
        clave = movimiento.repuesto_id, movimiento.ubicacion_id
        variaciones[clave][0] += movimiento.variacion_fisica
        variaciones[clave][1] += movimiento.variacion_reservada

    existencias = sesion.de_tipo(RepuestoXUbicacionDb)
    assert existencias
    for existencia in existencias:
        clave = existencia.repuesto_id, existencia.ubicacion_id
        assert [existencia.cantidad_fisica, existencia.cantidad_reservada] == variaciones[clave], clave


def test_lo_reservado_coincide_con_lo_pendiente_de_las_reservas(cargados):
    sesion, _ = cargados

    reservado = sum(e.cantidad_reservada for e in sesion.de_tipo(RepuestoXUbicacionDb))
    pendiente = sum(i.cantidad - i.cantidad_consumida for i in sesion.de_tipo(ItemReservaDb))

    assert reservado == pendiente > 0


def test_hay_repuestos_en_alerta_y_repuestos_con_stock_suficiente(cargados):
    sesion, _ = cargados
    disponible = defaultdict(int)
    for existencia in sesion.de_tipo(RepuestoXUbicacionDb):
        disponible[existencia.repuesto_id] += existencia.cantidad_fisica - existencia.cantidad_reservada

    en_alerta = {disponible[r.id] <= r.stock_minimo for r in sesion.de_tipo(RepuestoDb) if r.id in disponible}

    assert en_alerta == {True, False}


def test_toda_clave_foranea_apunta_a_un_registro_cargado(cargados):
    sesion, _ = cargados
    ids = defaultdict(set, {"usuarios": set(USUARIOS.values())})
    for entidad in sesion.agregados:
        if getattr(entidad, "id", None) is not None:
            ids[type(entidad).__tablename__].add(entidad.id)

    for entidad in sesion.agregados:
        for columna in type(entidad).__table__.columns:
            for foranea in columna.foreign_keys:
                valor = getattr(entidad, columna.name)
                assert valor is None or valor in ids[foranea.column.table.name], (
                    f"{type(entidad).__name__}.{columna.name}={valor} no existe en {foranea.column.table.name}"
                )


# --- Usuarios de prueba ---------------------------------------------------------------------


class ServicioDeUsuarios:
    """Doble de ServicioAutenticacion: guarda roles y usuarios en memoria."""

    def __init__(self, existentes: dict[str, str] | None = None):
        self.roles = set((existentes or {}).values())
        self.usuarios = {
            correo: SimpleNamespace(id=numero, correo=correo, roles=[SimpleNamespace(nombre=rol)], contrasena="previa")
            for numero, (correo, rol) in enumerate((existentes or {}).items(), start=1)
        }
        self.creados = []
        self.sesion = SimpleNamespace(scalars=self._roles)

    async def _roles(self, _consulta):
        return SimpleNamespace(all=lambda: list(self.roles))

    async def crear_rol(self, dto):
        self.roles.add(dto.nombre)

    async def buscar_usuario_por_correo(self, correo):
        return self.usuarios.get(correo)

    async def crear_usuario(self, dto):
        nuevo = SimpleNamespace(id=100 + len(self.creados), correo=dto.correo, contrasena=dto.contrasena,
                                roles=[SimpleNamespace(nombre=rol) for rol in dto.roles])
        self.usuarios[dto.correo] = nuevo
        self.creados.append(nuevo)
        return nuevo


def test_crea_los_cuatro_roles_y_cinco_usuarios_con_la_contrasena_de_prueba():
    servicio = ServicioDeUsuarios()

    ids = correr(paso_01_usuarios._asegurar_usuarios(servicio))

    assert servicio.roles == {
        "operario_maquina", "empleado_mantenimiento", "encargado_mantenimiento", "gerencia_administracion",
    }
    assert len(ids) == len(servicio.creados) == 5
    assert {u.contrasena for u in servicio.creados} == {paso_01_usuarios.CONTRASENA_DUMMY}


def test_reutiliza_los_usuarios_existentes_sin_tocar_sus_contrasenas():
    existentes = {correo: rol for _, rol, *_, correo in paso_01_usuarios.USUARIOS if correo != "operario2@test"}
    servicio = ServicioDeUsuarios(existentes)

    ids = correr(paso_01_usuarios._asegurar_usuarios(servicio))

    assert [u.correo for u in servicio.creados] == ["operario2@test"]
    assert servicio.usuarios["encargado@test"].contrasena == "previa"
    assert ids["encargado"] == servicio.usuarios["encargado@test"].id


def test_un_usuario_existente_con_otro_rol_se_rechaza():
    servicio = ServicioDeUsuarios({"encargado@test": "operario_maquina"})

    with pytest.raises(ValueError, match="encargado@test"):
        correr(paso_01_usuarios._asegurar_usuarios(servicio))


# --- Comando: no duplica y reinicia sin tocar usuarios -------------------------------------


@pytest.fixture
def ejecucion(monkeypatch):
    """Reemplaza configuración, base y usuarios para correr _ejecutar en memoria."""
    sesiones = []

    def nueva_sesion(hay_datos):
        sesion = SesionFalsa(resultado_scalar=18 if hay_datos else 0)
        sesiones.append(sesion)
        return sesion

    async def sin_efecto():
        return None

    async def usuarios(_servicio):
        return USUARIOS

    def correr_con(hay_datos: bool, reiniciar: bool) -> str:
        sesion = nueva_sesion(hay_datos)

        class Contexto:
            async def __aenter__(self):
                return sesion

            async def __aexit__(self, *_):
                return False

        monkeypatch.setattr(modulo_datos_prueba, "load_config", lambda *a, **k: SimpleNamespace(
            database=SimpleNamespace(DB_TYPE="sqlite", DB_NAME=":memory:")))
        monkeypatch.setattr(modulo_datos_prueba, "init_db", sin_efecto)
        monkeypatch.setattr(modulo_datos_prueba, "dispose_db", sin_efecto)
        monkeypatch.setattr(modulo_datos_prueba, "get_sessionmaker", lambda: lambda: Contexto())
        monkeypatch.setattr(paso_01_usuarios, "_asegurar_usuarios", usuarios)
        return correr(modulo_datos_prueba._ejecutar("dev", reiniciar))

    return correr_con, sesiones


def test_si_ya_hay_datos_no_carga_nada(ejecucion):
    correr_con, sesiones = ejecucion

    mensaje = correr_con(hay_datos=True, reiniciar=False)

    assert "no se cargó nada" in mensaje
    assert sesiones[0].agregados == [] and not sesiones[0].commit_hecho


def test_reiniciar_borra_solo_el_dominio_y_vuelve_a_cargar(ejecucion):
    correr_con, sesiones = ejecucion

    mensaje = correr_con(hay_datos=True, reiniciar=True)

    borradas = [sql(s)[0].split()[2] for s in sesiones[0].sentencias if sql(s)[0].startswith("DELETE")]
    assert borradas == [clase.__tablename__ for clase in modulo_datos_prueba.TABLAS_DOMINIO]
    assert not {"usuarios", "roles", "usuarios_x_roles"} & set(borradas)
    assert "10 reparaciones" in mensaje
    assert sesiones[0].commit_hecho
