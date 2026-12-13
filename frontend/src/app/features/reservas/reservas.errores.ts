import { HttpErrorResponse } from '@angular/common/http';
import { ErrorApiDto } from './reservas.models';

/** Usa el mensaje que devuelve el backend (ErrorResponseDto) y, si no hay, el texto por defecto. */
export function mensajeDe(error: unknown, porDefecto: string): string {
  const cuerpo = error instanceof HttpErrorResponse ? (error.error as Partial<ErrorApiDto> | null) : null;
  return cuerpo?.mensaje ?? porDefecto;
}
