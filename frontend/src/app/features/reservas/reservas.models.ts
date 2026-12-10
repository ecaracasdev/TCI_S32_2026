/** Subconjunto de docs/spec/openapi-v0.json que usa la vista de reservas. */

export interface Pagina<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}

/** Máquina de estados de Reserva: nace activa y termina ejecutada o liberada. */
export type EstadoReserva = 'activa' | 'ejecutada' | 'liberada';

export interface RepuestoResumenDto {
  id: number;
  codigo: string;
  nombre: string;
}

export interface UbicacionResumenDto {
  id: number;
  codigo: string;
  descripcion?: string | null;
}

export interface ItemReservaDto {
  id: number;
  repuesto: RepuestoResumenDto;
  ubicacion: UbicacionResumenDto;
  cantidad: number;
  cantidad_consumida: number;
}

export interface ReservaDto {
  id: number;
  creada_por_usuario_id: number;
  titulo: string;
  motivo?: string | null;
  planificada_para: string;
  estado: EstadoReserva;
  autorizada_por_usuario_id?: number | null;
  liberada_por_usuario_id?: number | null;
  creada_en: string;
  liberada_en?: string | null;
  ejecutada_en?: string | null;
  items: ItemReservaDto[];
}

export interface ItemReservaCreateDto {
  repuesto_id: number;
  ubicacion_id: number;
  cantidad: number;
}

export interface ReservaCreateDto {
  titulo: string;
  motivo?: string | null;
  planificada_para: string;
  items: ItemReservaCreateDto[];
}

export interface EjecutarReservaItemDto {
  item_reserva_id: number;
  cantidad_consumida: number;
}

export interface EjecutarReservaDto {
  items: EjecutarReservaItemDto[];
}

/** Cuerpo de error del contrato v0 (`ErrorResponseDto`). */
export interface ErrorApiDto {
  codigo: string;
  mensaje: string;
}
