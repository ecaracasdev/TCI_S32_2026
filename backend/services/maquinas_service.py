"""Operaciones del catálogo de máquinas."""

from db.db_models.catalogo import MaquinaDb, RepuestoDb, TipoMaquinaDb
from db.db_models.fechas import fecha_actual
from models.catalogo_mdl import MaquinaResponseDto
from repositories.maquinas_repository import RepositorioMaquinas


class ErrorTipoMaquina(Exception):
    """Rechazo de una operación sobre la lista de repuestos de un tipo de máquina."""

    def __init__(self, codigo_http: int, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.codigo_http = codigo_http
        self.codigo = codigo
        self.mensaje = mensaje


class ServicioMaquinas:
    """Coordina las consultas y modificaciones del catálogo."""

    def __init__(self, repositorio: RepositorioMaquinas):
        self.repositorio = repositorio

    async def serializar(self, maquina: MaquinaDb):
        """Incluye el tipo de máquina exigido por el contrato v0."""
        tipo = await self.repositorio.obtener(TipoMaquinaDb, maquina.tipo_maquina_id)
        datos = maquina.model_dump()
        datos["tipo_maquina"] = tipo
        return MaquinaResponseDto.model_validate(datos)

    async def listar_maquinas(self, desplazamiento: int, limite: int):
        """Devuelve máquinas paginadas con su tipo."""
        maquinas, total = await self.repositorio.listar(MaquinaDb, desplazamiento, limite)
        return {
            "items": [await self.serializar(maquina) for maquina in maquinas],
            "total": total,
            "offset": desplazamiento,
            "limit": limite,
        }

    async def actualizar(self, maquina: MaquinaDb, cambios: dict):
        """Aplica los campos enviados y actualiza la fecha de modificación."""
        for campo, valor in cambios.items():
            setattr(maquina, campo, valor)
        maquina.actualizado_en = fecha_actual()
        return await self.repositorio.guardar(maquina)

    async def _validar_repuestos(self, items: list[dict]) -> None:
        """Cada repuesto existe y aparece una sola vez en la lista."""
        ids = [item["repuesto_id"] for item in items]
        if len(set(ids)) != len(ids):
            raise ErrorTipoMaquina(422, "repuesto_duplicado", "Hay repuestos repetidos en la lista.")
        for repuesto_id in ids:
            if await self.repositorio.obtener(RepuestoDb, repuesto_id) is None:
                raise ErrorTipoMaquina(404, "repuesto_inexistente", "Repuesto inexistente.")

    async def crear_tipo(self, datos: dict):
        """Crea el tipo con su lista inicial de repuestos; si algún repuesto no es válido, no crea nada."""
        valores = dict(datos)
        repuestos = valores.pop("repuestos", [])
        await self._validar_repuestos(repuestos)
        tipo = await self.repositorio.guardar(TipoMaquinaDb(**valores))
        if repuestos:
            await self.repositorio.reemplazar_repuestos_de_tipo(tipo.id, repuestos)
        return tipo

    async def listar_repuestos_de_tipo(self, tipo_id: int) -> dict:
        """La lista de repuestos del tipo con el formato del contrato."""
        filas = await self.repositorio.repuestos_de_tipo(tipo_id)
        items = [{"repuesto": repuesto, "cantidad_minima": cantidad} for cantidad, repuesto in filas]
        return {"items": items, "total": len(items), "offset": 0, "limit": max(len(items), 1)}

    async def reemplazar_repuestos_de_tipo(self, tipo_id: int, items: list[dict]) -> dict:
        """Reemplaza la lista completa de repuestos del tipo."""
        await self._validar_repuestos(items)
        await self.repositorio.reemplazar_repuestos_de_tipo(tipo_id, items)
        return await self.listar_repuestos_de_tipo(tipo_id)
