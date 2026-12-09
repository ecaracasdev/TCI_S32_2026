"""Pruebas unitarias de RN-05 y RN-09: avisos con un notificador espía, sin DB ni app."""

import asyncio
import importlib
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from services import notificaciones
from services.avisos_service import Avisador
from services.notificaciones import NotificadorFalso
from services.reservas_service import ErrorReserva, ServicioReservas


class DestinatariosFalsos:
    def __init__(self, disponible=1, minimo=2):
        self.datos = ("REP-1", "Rodamiento", disponible, minimo)

    async def correos_por_roles(self, roles):
        return [f"{rol}@demo.invalid" for rol in roles]

    async def correo_de_usuario(self, usuario_id):
        return f"usuario{usuario_id}@demo.invalid" if usuario_id else None

    async def disponible_y_minimo(self, repuesto_id):
        return self.datos


def avisador(**kw):
    espia = NotificadorFalso()
    return espia, Avisador(espia, DestinatariosFalsos(**kw))


class RepoReservaFalso:
    """Repositorio mínimo de una reserva con una partida de 5 unidades, 2 ya consumidas."""

    def __init__(self, estado_en_base="activa"):
        self.sesion = None
        self.liberado = []
        self.estado_en_base = estado_en_base
        self.cambios = {}

    async def cambiar_estado(self, reserva_id, desde, hacia, **valores):
        if self.estado_en_base != desde:
            return False
        self.estado_en_base = hacia
        self.cambios = valores
        return True

    async def refrescar(self, reserva):
        reserva.estado = self.estado_en_base
        for campo, valor in self.cambios.items():
            setattr(reserva, campo, valor)
        return reserva

    async def items_por_reserva(self, ids):
        item = SimpleNamespace(id=1, repuesto_id=1, ubicacion_id=1, cantidad=5, cantidad_consumida=2)
        return {ids[0]: [(item, SimpleNamespace(codigo="REP-1"), None)]}

    async def liberar(self, repuesto_id, ubicacion_id, cantidad):
        self.liberado.append(cantidad)
        return True

    async def guardar(self, obj):
        return obj


def reserva(estado="activa"):
    return SimpleNamespace(
        id=7, titulo="Parada de línea", estado=estado, creada_por_usuario_id=3,
        planificada_para=datetime(2026, 12, 20, 8, 0, tzinfo=UTC),
        autorizada_por_usuario_id=None, liberada_por_usuario_id=None, liberada_en=None,
    )


class ServicioSinSerializar(ServicioReservas):
    async def serializar(self, reservas):
        return reservas


def test_liberacion_autorizada_avisa_destinatarios_e_impacto():
    espia, avisos = avisador()
    servicio = ServicioSinSerializar(RepoReservaFalso(), avisos)
    asyncio.run(servicio.liberar(reserva(), usuario_id=9))
    (aviso,) = espia.enviados
    assert aviso.evento == notificaciones.RESERVA_LIBERADA
    assert set(aviso.destinatarios) == {"encargado_mantenimiento@demo.invalid", "usuario3@demo.invalid"}
    assert "3 x REP-1" in aviso.impacto and "2026-12-20" in aviso.impacto


def test_liberacion_rechazada_no_avisa():
    espia, avisos = avisador()
    servicio = ServicioSinSerializar(RepoReservaFalso(), avisos)
    with pytest.raises(ErrorReserva):
        asyncio.run(servicio.liberar(reserva("ejecutada"), usuario_id=9))
    assert espia.enviados == []


def test_liberacion_que_pierde_la_transicion_concurrente_no_avisa():
    espia, avisos = avisador()
    repositorio = RepoReservaFalso(estado_en_base="liberada")
    servicio = ServicioSinSerializar(repositorio, avisos)
    with pytest.raises(ErrorReserva) as rechazo:
        asyncio.run(servicio.liberar(reserva(), usuario_id=9))
    assert rechazo.value.codigo == "reserva_no_activa"
    assert repositorio.liberado == []
    assert espia.enviados == []


def test_alerta_de_umbral_cuando_disponible_es_igual_al_minimo():
    espia, avisos = avisador(disponible=2, minimo=2)
    asyncio.run(avisos.alertas_de_umbral([1, 1]))
    (aviso,) = espia.enviados
    assert aviso.evento == notificaciones.ALERTA_DE_UMBRAL
    assert "REP-1" in aviso.mensaje and "2 disponibles" in aviso.mensaje
    assert set(aviso.destinatarios) == {"encargado_mantenimiento@demo.invalid", "gerencia_administracion@demo.invalid"}


def test_sin_alerta_si_disponible_supera_el_minimo():
    espia, avisos = avisador(disponible=3, minimo=2)
    asyncio.run(avisos.alertas_de_umbral([1]))
    assert espia.enviados == []


def test_eventos_de_rn09_con_contenido_y_destinatario():
    espia, avisos = avisador()
    asyncio.run(avisos.incidente_reportado(SimpleNamespace(id=4, descripcion="Pierde aceite", turno="noche"), "M-01"))
    asyncio.run(avisos.cambio_de_parte("REP-1", 2, "Reparación 1."))
    asyncio.run(avisos.solicitud_de_compra(SimpleNamespace(id=5, urgencia="alta"), 3))
    asyncio.run(avisos.informe_de_resolucion(4, "Se cambió el sello.", 8))
    por_evento = {a.evento: a for a in espia.enviados}
    assert set(por_evento) == {
        notificaciones.INCIDENTE_REPORTADO, notificaciones.CAMBIO_DE_PARTE,
        notificaciones.SOLICITUD_DE_COMPRA, notificaciones.INFORME_DE_RESOLUCION,
    }
    assert "Pierde aceite" in por_evento["incidente_reportado"].mensaje
    assert "M-01" in por_evento["incidente_reportado"].asunto
    assert por_evento["incidente_reportado"].destinatarios == ("encargado_mantenimiento@demo.invalid",)
    assert "2 unidades de REP-1" in por_evento["cambio_de_parte"].mensaje
    assert por_evento["solicitud_de_compra"].destinatarios == ("gerencia_administracion@demo.invalid",)
    assert "3 partidas" in por_evento["solicitud_de_compra"].mensaje
    assert "usuario8@demo.invalid" in por_evento["informe_de_resolucion"].destinatarios
    assert por_evento["informe_de_resolucion"].mensaje == "Se cambió el sello."



def _usuario(*roles):
    return SimpleNamespace(id=9, roles=[SimpleNamespace(nombre=rol) for rol in roles])


def _dependencias(ruta):
    pendientes, llamadas = list(ruta.dependant.dependencies), []
    while pendientes:
        dependencia = pendientes.pop()
        llamadas.append(dependencia.call)
        pendientes.extend(dependencia.dependencies)
    return llamadas


def test_liberar_como_empleado_da_403_antes_de_llegar_al_servicio_que_avisa():
    from fastapi import HTTPException

    reservas_router = importlib.import_module("routers.reservas_router")

    ruta = next(r for r in reservas_router.router.routes if r.path == "/api/v0/reservas/{reserva_id}/liberacion")
    assert reservas_router.liberacion in _dependencias(ruta)

    with pytest.raises(HTTPException) as rechazo:
        asyncio.run(reservas_router.liberacion(usuario=_usuario("empleado_mantenimiento")))
    assert rechazo.value.status_code == 403

    encargado = _usuario("encargado_mantenimiento")
    assert asyncio.run(reservas_router.liberacion(usuario=encargado)) is encargado


def test_el_servicio_de_reservas_avisa_por_el_notificador_inyectado():
    reservas_router = importlib.import_module("routers.reservas_router")

    espia = notificaciones.NotificadorFalso()
    servicio = reservas_router.obtener_servicio(sesion=None, notificador=espia)
    assert servicio.avisos.notificador is espia
