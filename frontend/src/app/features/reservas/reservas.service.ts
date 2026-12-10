import { Observable } from 'rxjs';
import { EjecutarReservaDto, ReservaCreateDto, ReservaDto } from './reservas.models';

/**
 * Contrato de datos de las vistas de reservas (EC-05).
 * Lo cumplen ReservasHttpService (API real) y MockReservasService (en memoria).
 * Es una clase abstracta y no una interface porque Angular la usa como token de inyección.
 */
export abstract class ReservasService {
  abstract listar(): Observable<ReservaDto[]>;
  abstract obtenerPorId(id: number): Observable<ReservaDto>;
  abstract crear(datos: ReservaCreateDto): Observable<ReservaDto>;
  abstract liberar(id: number): Observable<ReservaDto>;
  abstract ejecutar(id: number, datos: EjecutarReservaDto): Observable<ReservaDto>;
}
