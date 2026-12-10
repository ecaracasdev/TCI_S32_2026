"""Consultas de stock para el contrato v0."""

from repositories.stock_repository import RepositorioStock


class ServicioStock:
    """Coordina las consultas de stock."""

    def __init__(self, repositorio: RepositorioStock):
        self.repositorio = repositorio

    async def listar_alertas(self, offset: int, limit: int):
        """Devuelve las alertas paginadas con el formato del contrato."""
        filas, total = await self.repositorio.listar_alertas(offset, limit)
        return {
            "items": [
                {
                    "repuesto": {"id": fila.id, "codigo": fila.codigo, "nombre": fila.nombre},
                    "stock_disponible": fila.stock_disponible,
                    "stock_minimo": fila.stock_minimo,
                }
                for fila in filas
            ],
            "total": total,
            "offset": offset,
            "limit": limit,
        }

    async def listar_movimientos(
        self, offset: int, limit: int, repuesto_id: int | None, ubicacion_id: int | None
    ):
        """Devuelve los movimientos paginados con el formato del contrato."""
        filas, total = await self.repositorio.listar_movimientos(offset, limit, repuesto_id, ubicacion_id)
        return {
            "items": [
                {
                    "id": movimiento.id,
                    "repuesto": {"id": movimiento.repuesto_id, "codigo": codigo_repuesto, "nombre": nombre_repuesto},
                    "ubicacion": {"id": movimiento.ubicacion_id, "codigo": codigo_ubicacion, "descripcion": descripcion},
                    "tipo_movimiento": movimiento.tipo_movimiento,
                    "cantidad": movimiento.cantidad,
                    "variacion_fisica": movimiento.variacion_fisica,
                    "variacion_reservada": movimiento.variacion_reservada,
                    "realizado_por_usuario_id": movimiento.realizado_por_usuario_id,
                    "ocurrido_en": movimiento.ocurrido_en,
                    "motivo": movimiento.motivo,
                    "item_recepcion_compra_id": movimiento.item_recepcion_compra_id,
                    "uso_repuesto_reparacion_id": movimiento.uso_repuesto_reparacion_id,
                    "item_reserva_id": movimiento.item_reserva_id,
                    "pedido_compra_id": pedido_id,
                    "reparacion_id": reparacion_id,
                    "reserva_id": reserva_id,
                }
                for (
                    movimiento, codigo_repuesto, nombre_repuesto, codigo_ubicacion,
                    descripcion, pedido_id, reparacion_id, reserva_id,
                ) in filas
            ],
            "total": total,
            "offset": offset,
            "limit": limit,
        }
