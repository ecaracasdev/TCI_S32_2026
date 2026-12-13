import { Observable } from 'rxjs';
import {
  DatosMaquina,
  MaquinaDto,
  RepuestoDeTipoCreateDto,
  RepuestoDeTipoDto,
  TipoMaquinaDto,
} from './maquinas.models';

export abstract class MaquinasService {
  abstract listar(): Observable<MaquinaDto[]>;
  abstract obtenerPorId(id: number): Observable<MaquinaDto>;
  abstract listarTipos(): Observable<TipoMaquinaDto[]>;
  abstract crearTipo(nombre: string, repuestos?: RepuestoDeTipoCreateDto[]): Observable<TipoMaquinaDto>;
  /** Repuestos asociados al tipo de máquina (EC-05). */
  abstract listarRepuestosDeTipo(tipoId: number): Observable<RepuestoDeTipoDto[]>;
  /** Reemplaza la lista completa de repuestos del tipo. */
  abstract reemplazarRepuestosDeTipo(
    tipoId: number,
    items: RepuestoDeTipoCreateDto[],
  ): Observable<RepuestoDeTipoDto[]>;
  abstract crear(datos: DatosMaquina): Observable<MaquinaDto>;
  abstract actualizar(id: number, datos: Partial<DatosMaquina> & { estado?: string }): Observable<MaquinaDto>;
}
