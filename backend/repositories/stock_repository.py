"""Consultas de persistencia de existencias y alertas de stock."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.db_models.catalogo import RepuestoDb, RepuestoXUbicacionDb, UbicacionDb
from db.db_models.compras import ItemRecepcionCompraDb, RecepcionCompraDb
from db.db_models.incidencias import UsoRepuestoReparacionDb
from db.db_models.reservas import ItemReservaDb
from db.db_models.stock import MovimientoStockDb


class RepositorioStock:
    """Accede a las existencias mediante la sesión de la solicitud."""

    def __init__(self, sesion: AsyncSession):
        self.sesion = sesion

    async def listar_alertas(self, offset: int, limit: int):
        """Devuelve una página y el total de repuestos con disponible bajo el umbral."""
        disponible = func.coalesce(
            func.sum(
                RepuestoXUbicacionDb.cantidad_fisica
                - RepuestoXUbicacionDb.cantidad_reservada
            ),
            0,
        ).label("stock_disponible")
        alertas = (
            select(
                RepuestoDb.id, RepuestoDb.codigo, RepuestoDb.nombre,
                RepuestoDb.stock_minimo, disponible,
            )
            .outerjoin(RepuestoXUbicacionDb, RepuestoDb.id == RepuestoXUbicacionDb.repuesto_id)
            .group_by(RepuestoDb.id, RepuestoDb.codigo, RepuestoDb.nombre, RepuestoDb.stock_minimo)
            .having(disponible <= RepuestoDb.stock_minimo)
            .subquery()
        )
        total = (await self.sesion.execute(select(func.count()).select_from(alertas))).scalar_one()
        consulta = select(alertas).order_by(alertas.c.id).offset(offset).limit(limit)
        items = (await self.sesion.execute(consulta)).all()
        return items, total

    async def obtener_repuesto(self, repuesto_id: int) -> RepuestoDb | None:
        return await self.sesion.get(RepuestoDb, repuesto_id)

    async def listar_movimientos(
        self, offset: int, limit: int, repuesto_id: int | None, ubicacion_id: int | None
    ):
        """Devuelve una página de movimientos, los más recientes primero, con su origen.

        El origen sale de los vínculos del movimiento: la recepción lleva al pedido de compra,
        el uso a la reparación y la partida de reserva a la reserva (RN-06).
        """
        filtros = []
        if repuesto_id is not None:
            filtros.append(MovimientoStockDb.repuesto_id == repuesto_id)
        if ubicacion_id is not None:
            filtros.append(MovimientoStockDb.ubicacion_id == ubicacion_id)

        total = (
            await self.sesion.execute(select(func.count()).select_from(MovimientoStockDb).where(*filtros))
        ).scalar_one()
        consulta = (
            select(
                MovimientoStockDb,
                RepuestoDb.codigo,
                RepuestoDb.nombre,
                UbicacionDb.codigo,
                UbicacionDb.descripcion,
                RecepcionCompraDb.pedido_compra_id,
                UsoRepuestoReparacionDb.reparacion_id,
                ItemReservaDb.reserva_id,
            )
            .join(RepuestoDb, RepuestoDb.id == MovimientoStockDb.repuesto_id)
            .join(UbicacionDb, UbicacionDb.id == MovimientoStockDb.ubicacion_id)
            .outerjoin(
                ItemRecepcionCompraDb,
                ItemRecepcionCompraDb.id == MovimientoStockDb.item_recepcion_compra_id,
            )
            .outerjoin(RecepcionCompraDb, RecepcionCompraDb.id == ItemRecepcionCompraDb.recepcion_id)
            .outerjoin(
                UsoRepuestoReparacionDb,
                UsoRepuestoReparacionDb.id == MovimientoStockDb.uso_repuesto_reparacion_id,
            )
            .outerjoin(ItemReservaDb, ItemReservaDb.id == MovimientoStockDb.item_reserva_id)
            .where(*filtros)
            .order_by(MovimientoStockDb.ocurrido_en.desc(), MovimientoStockDb.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return (await self.sesion.execute(consulta)).all(), total
