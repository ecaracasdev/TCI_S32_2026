import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, map, of, switchMap, throwError } from 'rxjs';
import { RepuestosService } from '../repuestos/repuestos.service';
import {
  EjecutarReservaDto,
  ItemReservaDto,
  ReservaCreateDto,
  ReservaDto,
} from './reservas.models';
import { ReservasService } from './reservas.service';

/** Demostración: las reservas viven en memoria hasta recargar la página. */
@Injectable({ providedIn: 'root' })
export class MockReservasService extends ReservasService {
  private readonly repuestos = inject(RepuestosService);
  private reservas: ReservaDto[] = [];
  private siguienteId = 1;
  private siguienteItemId = 1;

  listar(): Observable<ReservaDto[]> {
    return of([...this.reservas].sort((a, b) => a.planificada_para.localeCompare(b.planificada_para)));
  }

  obtenerPorId(id: number): Observable<ReservaDto> {
    const reserva = this.reservas.find((item) => item.id === id);
    return reserva ? of(reserva) : throwError(() => rechazo(404, 'reserva_inexistente', 'Reserva inexistente.'));
  }

  crear(datos: ReservaCreateDto): Observable<ReservaDto> {
    return this.repuestos.listar().pipe(
      map((catalogo) => {
        const items: ItemReservaDto[] = datos.items.map((partida) => {
          const repuesto = catalogo.find((item) => item.id === partida.repuesto_id);
          const stock = repuesto?.stock?.find((fila) => fila.ubicacion_id === partida.ubicacion_id);
          if (!repuesto || !stock) throw rechazo(404, 'repuesto_inexistente', 'Repuesto o ubicación inexistente.');
          if (partida.cantidad > stock.cantidad_disponible) {
            throw rechazo(409, 'stock_insuficiente', 'No hay stock disponible suficiente para reservar una de las partidas.');
          }
          return {
            id: this.siguienteItemId++,
            repuesto: { id: repuesto.id, codigo: repuesto.codigo, nombre: repuesto.nombre },
            ubicacion: stock.ubicacion,
            cantidad: partida.cantidad,
            cantidad_consumida: 0,
          };
        });
        const reserva: ReservaDto = {
          id: this.siguienteId++,
          creada_por_usuario_id: 0,
          titulo: datos.titulo,
          motivo: datos.motivo ?? null,
          planificada_para: datos.planificada_para,
          estado: 'activa',
          creada_en: new Date().toISOString(),
          items,
        };
        this.reservas = [...this.reservas, reserva];
        return reserva;
      }),
    );
  }

  liberar(id: number): Observable<ReservaDto> {
    return this.obtenerPorId(id).pipe(
      map((reserva) => this.cerrar(reserva, { estado: 'liberada', liberada_en: new Date().toISOString() })),
    );
  }

  ejecutar(id: number, datos: EjecutarReservaDto): Observable<ReservaDto> {
    return this.obtenerPorId(id).pipe(
      switchMap((reserva) => {
        if (reserva.estado !== 'activa') return throwError(() => noActiva(reserva));
        for (const consumo of datos.items) {
          const item = reserva.items.find((fila) => fila.id === consumo.item_reserva_id);
          if (!item) return throwError(() => rechazo(404, 'partida_inexistente', 'La partida no pertenece a esta reserva.'));
          if (consumo.cantidad_consumida > item.cantidad) {
            return throwError(() => rechazo(409, 'consumo_excedido', 'Se consume más de lo reservado en una partida.'));
          }
        }
        const items = reserva.items.map((item) => ({
          ...item,
          cantidad_consumida: datos.items.find((c) => c.item_reserva_id === item.id)?.cantidad_consumida ?? 0,
        }));
        return of(this.cerrar(reserva, { estado: 'ejecutada', ejecutada_en: new Date().toISOString(), items }));
      }),
    );
  }

  private cerrar(reserva: ReservaDto, cambios: Partial<ReservaDto>): ReservaDto {
    if (reserva.estado !== 'activa') throw noActiva(reserva);
    const actualizada = { ...reserva, ...cambios };
    this.reservas = this.reservas.map((item) => (item.id === reserva.id ? actualizada : item));
    return actualizada;
  }
}

function noActiva(reserva: ReservaDto): HttpErrorResponse {
  return rechazo(409, 'reserva_no_activa', `La reserva está ${reserva.estado}; solo se opera sobre reservas activas.`);
}

function rechazo(status: number, codigo: string, mensaje: string): HttpErrorResponse {
  return new HttpErrorResponse({ status, error: { codigo, mensaje } });
}
