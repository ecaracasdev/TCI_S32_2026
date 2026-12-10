from datetime import datetime

from pydantic import AliasChoices, Field, PositiveInt, computed_field, field_validator

from .common_mdl import RequestDto, ResponseDto


class TipoMaquinaResumenDto(ResponseDto):
    id: int
    nombre: str


class TipoMaquinaResponseDto(TipoMaquinaResumenDto):
    descripcion: str | None = None
    activo: bool


class RepuestoDeTipoCreateDto(RequestDto):
    """Un repuesto de la lista de un tipo de máquina y la cantidad mínima que debe haber."""

    repuesto_id: PositiveInt
    cantidad_minima: PositiveInt = 1


class TipoMaquinaCreateDto(RequestDto):
    nombre: str = Field(min_length=1, max_length=100)
    descripcion: str | None = None
    repuestos: list[RepuestoDeTipoCreateDto] = Field(
        default_factory=list,
        description="Lista inicial de repuestos asociados al tipo; se puede cambiar después.",
    )


class ActualizarRepuestosDeTipoDto(RequestDto):
    """Lista completa de repuestos del tipo: reemplaza a la anterior; vacía, la deja sin repuestos."""

    items: list[RepuestoDeTipoCreateDto]


class UbicacionResumenDto(ResponseDto):
    id: int
    codigo: str
    descripcion: str | None = None


class UbicacionResponseDto(UbicacionResumenDto):
    activo: bool


class UbicacionCreateDto(RequestDto):
    codigo: str = Field(min_length=1, max_length=50, examples=["A-03-12"])
    descripcion: str | None = Field(default=None, max_length=255)


class MaquinaResponseDto(ResponseDto):
    id: int
    codigo: str
    tipo_maquina_id: int
    tipo_maquina: TipoMaquinaResumenDto = Field(
        validation_alias=AliasChoices("tipo_maquina", "machine_type")
    )
    numero_serie: str | None = None
    estado: str = Field(description="Estado definido por la máquina de estados del dominio.")
    fecha_instalacion: datetime | None = None
    creado_en: datetime
    actualizado_en: datetime | None = None


class MaquinaCreateDto(RequestDto):
    codigo: str = Field(min_length=1, max_length=100)
    tipo_maquina_id: PositiveInt
    numero_serie: str | None = Field(default=None, max_length=100)
    fecha_instalacion: datetime | None = None


class MaquinaUpdateDto(RequestDto):
    codigo: str | None = Field(default=None, min_length=1, max_length=100)
    tipo_maquina_id: PositiveInt | None = None
    numero_serie: str | None = Field(default=None, max_length=100)
    estado: str | None = None
    fecha_instalacion: datetime | None = None


class RepuestoResumenDto(ResponseDto):
    id: int
    codigo: str
    nombre: str


class RepuestoDeTipoResponseDto(ResponseDto):
    repuesto: RepuestoResumenDto
    cantidad_minima: PositiveInt


class StockUbicacionResponseDto(ResponseDto):
    ubicacion_id: int
    ubicacion: UbicacionResumenDto = Field(
        validation_alias=AliasChoices("ubicacion", "location")
    )
    cantidad_fisica: int = Field(ge=0)
    cantidad_reservada: int = Field(ge=0)

    @computed_field
    @property
    def cantidad_disponible(self) -> int:
        return self.cantidad_fisica - self.cantidad_reservada


class RepuestoResponseDto(ResponseDto):
    id: int
    codigo: str
    nombre: str
    descripcion: str | None = None
    stock_minimo: int = Field(ge=0)
    activo: bool
    creado_en: datetime
    actualizado_en: datetime | None = None
    stock: list[StockUbicacionResponseDto] = Field(
        default_factory=list,
        validation_alias=AliasChoices("stock", "stocks"),
    )

    @computed_field
    @property
    def stock_fisico_total(self) -> int:
        return sum(stock.cantidad_fisica for stock in self.stock)

    @computed_field
    @property
    def stock_reservado_total(self) -> int:
        return sum(stock.cantidad_reservada for stock in self.stock)

    @computed_field
    @property
    def stock_disponible_total(self) -> int:
        return sum(stock.cantidad_disponible for stock in self.stock)


class RepuestoCreateDto(RequestDto):
    codigo: str = Field(min_length=1, max_length=100)
    nombre: str = Field(min_length=1, max_length=200)
    descripcion: str | None = None
    stock_minimo: int = Field(ge=0, strict=True)

    @field_validator("codigo", "nombre", mode="before")
    @classmethod
    def quitar_espacios(cls, valor):
        return valor.strip() if isinstance(valor, str) else valor


class RepuestoUpdateDto(RequestDto):
    codigo: str | None = Field(default=None, min_length=1, max_length=100)
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    descripcion: str | None = None
    stock_minimo: int | None = Field(default=None, ge=0)
    activo: bool | None = None
