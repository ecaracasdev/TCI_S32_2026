"""Arma los avisos de RN-05 y RN-09 y los entrega al puerto `Notificador`.

Los servicios llaman a estos métodos solo después de completar la operación: si la
operación se rechaza, la excepción corta antes y no se avisa nada.
"""

from services.notificaciones import (
    ALERTA_DE_UMBRAL,
    CAMBIO_DE_PARTE,
    INCIDENTE_REPORTADO,
    INFORME_DE_RESOLUCION,
    RESERVA_LIBERADA,
    SOLICITUD_DE_COMPRA,
    Aviso,
    Notificador,
)

ENCARGADO = "encargado_mantenimiento"
GERENCIA = "gerencia_administracion"


class Avisador:
    """Resuelve destinatarios con `destinatarios` (repositorio) y emite por `notificador`."""

    def __init__(self, notificador: Notificador, destinatarios):
        self.notificador = notificador
        self.destinatarios = destinatarios

    async def _correos(self, roles: tuple[str, ...], *usuarios: int | None) -> tuple[str, ...]:
        correos = list(await self.destinatarios.correos_por_roles(roles))
        for usuario_id in usuarios:
            correo = await self.destinatarios.correo_de_usuario(usuario_id)
            if correo and correo not in correos:
                correos.append(correo)
        return tuple(correos)

    async def _emitir(self, evento, roles, asunto, mensaje, impacto="", usuarios=()):
        self.notificador.notificar(
            Aviso(evento, await self._correos(roles, *usuarios), asunto, mensaje, impacto)
        )

    async def incidente_reportado(self, incidencia, maquina_codigo: str) -> None:
        await self._emitir(
            INCIDENTE_REPORTADO, (ENCARGADO,),
            f"Incidente en la máquina {maquina_codigo}",
            f"Se reportó la incidencia {incidencia.id}: {incidencia.descripcion}",
            impacto=f"Máquina {maquina_codigo} con falla reportada (turno {incidencia.turno}).",
        )

    async def reserva_liberada(self, reserva, partidas: list[tuple[str, int]]) -> None:
        """RN-05: avisa la liberación y su impacto sobre lo planificado."""
        detalle = ", ".join(f"{cantidad} x {codigo}" for codigo, cantidad in partidas) or "sin stock pendiente"
        await self._emitir(
            RESERVA_LIBERADA, (ENCARGADO,),
            f"Reserva {reserva.id} liberada",
            f"El encargado liberó la reserva «{reserva.titulo}».",
            impacto=f"Lo planificado para {reserva.planificada_para:%Y-%m-%d %H:%M} pierde el stock apartado: {detalle}.",
            usuarios=(reserva.creada_por_usuario_id,),
        )

    async def cambio_de_parte(self, repuesto_codigo: str, cantidad: int, motivo: str) -> None:
        await self._emitir(
            CAMBIO_DE_PARTE, (ENCARGADO,),
            f"Cambio de parte: {repuesto_codigo}",
            f"Se consumieron {cantidad} unidades de {repuesto_codigo}. {motivo}",
            impacto=f"Stock físico de {repuesto_codigo} reducido en {cantidad}.",
        )

    async def solicitud_de_compra(self, pedido, cantidad_partidas: int) -> None:
        await self._emitir(
            SOLICITUD_DE_COMPRA, (GERENCIA,),
            f"Solicitud de compra {pedido.id}",
            f"Se creó el pedido de compra {pedido.id} ({pedido.urgencia}) con {cantidad_partidas} partidas.",
            impacto="Queda pendiente de aprobación.",
        )

    async def informe_de_resolucion(self, incidencia_id: int, resumen: str, reportante_id: int | None) -> None:
        await self._emitir(
            INFORME_DE_RESOLUCION, (ENCARGADO,),
            f"Incidencia {incidencia_id} resuelta",
            resumen,
            impacto="La incidencia pasa a resuelta.",
            usuarios=(reportante_id,),
        )

    async def alertas_de_umbral(self, repuesto_ids) -> None:
        """RN-02: avisa por cada repuesto que queda con disponible ≤ mínimo."""
        for repuesto_id in dict.fromkeys(repuesto_ids):
            datos = await self.destinatarios.disponible_y_minimo(repuesto_id)
            if datos is None:
                continue
            codigo, nombre, disponible, minimo = datos
            if disponible <= minimo:
                await self._emitir(
                    ALERTA_DE_UMBRAL, (ENCARGADO, GERENCIA),
                    f"Stock bajo: {codigo}",
                    f"{nombre} ({codigo}) tiene {disponible} disponibles y su mínimo es {minimo}.",
                    impacto="Conviene reponer.",
                )
