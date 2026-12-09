"""Puerto de notificaciones (RN-05, RN-09) y su adaptador falso por defecto.

El dominio solo conoce `Notificador`. No se envía correo real: el adaptador por defecto
registra cada aviso en el log y lo guarda en memoria para poder observarlo en las pruebas.
"""

from dataclasses import dataclass, field
from typing import Protocol

from logs import get_logger

# Eventos de RN-09 y el aviso de liberación de RN-05.
INCIDENTE_REPORTADO = "incidente_reportado"
CAMBIO_DE_PARTE = "cambio_de_parte"
SOLICITUD_DE_COMPRA = "solicitud_de_compra"
INFORME_DE_RESOLUCION = "informe_de_resolucion"
ALERTA_DE_UMBRAL = "alerta_de_umbral"
RESERVA_LIBERADA = "reserva_liberada"


@dataclass(frozen=True)
class Aviso:
    """Un aviso listo para enviar: qué pasó, a quién y con qué impacto."""

    evento: str
    destinatarios: tuple[str, ...]
    asunto: str
    mensaje: str
    impacto: str = ""


class Notificador(Protocol):
    """Puerto: cualquier canal capaz de entregar un aviso."""

    def notificar(self, aviso: Aviso) -> None: ...


@dataclass
class NotificadorFalso:
    """Adaptador por defecto: registra el aviso en el log y lo guarda para inspeccionarlo."""

    enviados: list[Aviso] = field(default_factory=list)

    def notificar(self, aviso: Aviso) -> None:
        self.enviados.append(aviso)
        get_logger().info(
            "[aviso:%s] para %s | %s | %s",
            aviso.evento, ", ".join(aviso.destinatarios) or "(sin destinatarios)", aviso.asunto, aviso.impacto,
        )


_notificador = NotificadorFalso()


def obtener_notificador() -> Notificador:
    """Dependencia de FastAPI: devuelve el notificador del proceso (falso por defecto)."""
    return _notificador
