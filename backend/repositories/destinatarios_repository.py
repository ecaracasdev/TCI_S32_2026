"""Consultas de apoyo a los avisos: correos por rol y umbral de un repuesto."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.db_models.catalogo import RepuestoDb, RepuestoXUbicacionDb
from db.db_models.identidad import RolDb, UsuarioDb, UsuarioXRolDb


class RepositorioDestinatarios:
    def __init__(self, sesion: AsyncSession):
        self.sesion = sesion

    async def correos_por_roles(self, roles: tuple[str, ...]) -> list[str]:
        consulta = (
            select(UsuarioDb.correo)
            .join(UsuarioXRolDb, UsuarioXRolDb.usuario_id == UsuarioDb.id)
            .join(RolDb, RolDb.id == UsuarioXRolDb.rol_id)
            .where(RolDb.nombre.in_(roles))
            .distinct()
            .order_by(UsuarioDb.correo)
        )
        return list(await self.sesion.scalars(consulta))

    async def correo_de_usuario(self, usuario_id: int | None) -> str | None:
        if usuario_id is None:
            return None
        return await self.sesion.scalar(select(UsuarioDb.correo).where(UsuarioDb.id == usuario_id))

    async def disponible_y_minimo(self, repuesto_id: int):
        """Devuelve (codigo, nombre, disponible total, mínimo) del repuesto, o None si no existe."""
        disponible = func.coalesce(
            func.sum(RepuestoXUbicacionDb.cantidad_fisica - RepuestoXUbicacionDb.cantidad_reservada), 0
        )
        fila = (
            await self.sesion.execute(
                select(RepuestoDb.codigo, RepuestoDb.nombre, disponible, RepuestoDb.stock_minimo)
                .outerjoin(RepuestoXUbicacionDb, RepuestoDb.id == RepuestoXUbicacionDb.repuesto_id)
                .where(RepuestoDb.id == repuesto_id)
                .group_by(RepuestoDb.id)
            )
        ).first()
        return tuple(fila) if fila else None
