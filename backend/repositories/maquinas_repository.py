"""Consultas de persistencia del catálogo de máquinas."""

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.db_models.catalogo import RepuestoDb, TipoMaquinaXRepuestoDb


class RepositorioMaquinas:
    """Accede a las máquinas y tipos mediante la sesión de la solicitud."""

    def __init__(self, sesion: AsyncSession):
        self.sesion = sesion

    async def listar(self, modelo, desplazamiento: int, limite: int):
        """Devuelve una página y la cantidad total de registros."""
        total = await self.sesion.scalar(select(func.count()).select_from(modelo))
        consulta = select(modelo).order_by(modelo.id).offset(desplazamiento).limit(limite)
        registros = await self.sesion.scalars(consulta)
        return list(registros), total

    async def obtener(self, modelo, identificador: int):
        """Busca un registro por su identificador."""
        return await self.sesion.get(modelo, identificador)

    async def guardar(self, entidad):
        """Persiste los cambios dentro de la transacción de la solicitud."""
        self.sesion.add(entidad)
        await self.sesion.flush()
        await self.sesion.refresh(entidad)
        return entidad

    async def repuestos_de_tipo(self, tipo_id: int):
        """Devuelve (cantidad mínima, repuesto) de la lista del tipo, ordenada por código."""
        consulta = (
            select(TipoMaquinaXRepuestoDb.cantidad_minima, RepuestoDb)
            .join(RepuestoDb, RepuestoDb.id == TipoMaquinaXRepuestoDb.repuesto_id)
            .where(TipoMaquinaXRepuestoDb.tipo_maquina_id == tipo_id)
            .order_by(RepuestoDb.codigo)
        )
        return (await self.sesion.execute(consulta)).all()

    async def reemplazar_repuestos_de_tipo(self, tipo_id: int, items: list[dict]) -> None:
        """Deja como lista del tipo exactamente los items recibidos, dentro de la misma transacción."""
        await self.sesion.execute(
            delete(TipoMaquinaXRepuestoDb).where(TipoMaquinaXRepuestoDb.tipo_maquina_id == tipo_id)
        )
        self.sesion.add_all(
            TipoMaquinaXRepuestoDb(
                tipo_maquina_id=tipo_id, repuesto_id=item["repuesto_id"], cantidad_minima=item["cantidad_minima"]
            )
            for item in items
        )
        await self.sesion.flush()
