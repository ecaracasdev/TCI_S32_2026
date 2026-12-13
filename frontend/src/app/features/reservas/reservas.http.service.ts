import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, map } from 'rxjs';
import { environment } from '../../../environments/environment';
import { EjecutarReservaDto, Pagina, ReservaCreateDto, ReservaDto } from './reservas.models';
import { ReservasService } from './reservas.service';

const LIMITE_LISTADO = 100;

@Injectable({ providedIn: 'root' })
export class ReservasHttpService extends ReservasService {
  private readonly http = inject(HttpClient);
  private readonly url = `${environment.apiUrl}/api/v0/reservas`;

  listar(): Observable<ReservaDto[]> {
    const params = new HttpParams().set('limit', LIMITE_LISTADO);
    return this.http.get<Pagina<ReservaDto>>(this.url, { params }).pipe(map((pagina) => pagina.items));
  }

  obtenerPorId(id: number): Observable<ReservaDto> {
    return this.http.get<ReservaDto>(`${this.url}/${id}`);
  }

  crear(datos: ReservaCreateDto): Observable<ReservaDto> {
    return this.http.post<ReservaDto>(this.url, datos);
  }

  liberar(id: number): Observable<ReservaDto> {
    return this.http.post<ReservaDto>(`${this.url}/${id}/liberacion`, {});
  }

  ejecutar(id: number, datos: EjecutarReservaDto): Observable<ReservaDto> {
    return this.http.post<ReservaDto>(`${this.url}/${id}/ejecucion`, datos);
  }
}
