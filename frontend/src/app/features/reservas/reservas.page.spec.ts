import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Observable, of, throwError } from 'rxjs';
import { SessionService } from '../../core/auth/session.service';
import { ReservaDto } from './reservas.models';
import { ReservasService } from './reservas.service';
import { ReservasPage } from './reservas.page';

const RESERVAS = [
  { id: 1, titulo: 'Cambio de rodamientos', estado: 'activa', planificada_para: '2026-12-20T10:00:00Z', items: [{}, {}] },
  { id: 2, titulo: 'Revisión de la banda', estado: 'liberada', planificada_para: '2026-12-22T10:00:00Z', items: [{}] },
] as unknown as ReservaDto[];

class ServicioFalso extends ReservasService {
  constructor(private readonly respuesta: Observable<ReservaDto[]>) {
    super();
  }
  listar() {
    return this.respuesta;
  }
  obtenerPorId(): Observable<never> {
    throw new Error('no se usa');
  }
  crear(): Observable<never> {
    throw new Error('no se usa');
  }
  liberar(): Observable<never> {
    throw new Error('no se usa');
  }
  ejecutar(): Observable<never> {
    throw new Error('no se usa');
  }
}

async function montar(respuesta: Observable<ReservaDto[]>, roles = ['encargado_mantenimiento']) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      { provide: ReservasService, useValue: new ServicioFalso(respuesta) },
      { provide: SessionService, useValue: { roles: signal(roles) } },
    ],
  });
  const fixture = TestBed.createComponent(ReservasPage);
  await fixture.whenStable();
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

describe('ReservasPage', () => {
  it('lista las reservas con su estado', async () => {
    const el = await montar(of(RESERVAS));
    expect(el.textContent).toContain('Cambio de rodamientos');
    expect(el.textContent).toContain('Revisión de la banda');
    expect(el.textContent).toContain('Activa');
    expect(el.textContent).toContain('Liberada');
  });

  it('avisa cuando no hay reservas', async () => {
    const el = await montar(of([]));
    expect(el.textContent).toContain('Todavía no hay reservas.');
  });

  it('si falla la carga muestra el error con opción de reintentar', async () => {
    const el = await montar(throwError(() => new Error('caído')));
    expect(el.querySelector('[role="alert"]')?.textContent).toContain('No se pudieron cargar las reservas.');
    expect(el.textContent).toContain('Reintentar');
  });

  it('el botón de nueva reserva lo ven empleado y encargado, no gerencia', async () => {
    for (const rol of ['empleado_mantenimiento', 'encargado_mantenimiento']) {
      const el = await montar(of(RESERVAS), [rol]);
      expect(el.textContent, rol).toContain('Nueva reserva');
      TestBed.resetTestingModule();
    }
    const el = await montar(of(RESERVAS), ['gerencia_administracion']);
    expect(el.textContent).not.toContain('Nueva reserva');
  });
});
