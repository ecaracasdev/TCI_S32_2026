import { HttpErrorResponse } from '@angular/common/http';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { Observable, Subject, of, throwError } from 'rxjs';
import { SessionService } from '../../core/auth/session.service';
import { EjecutarReservaDto, EstadoReserva, ReservaDto } from './reservas.models';
import { ReservasService } from './reservas.service';
import { ReservaDetallePage } from './reserva-detalle.page';

function reserva(estado: EstadoReserva, extra: Partial<ReservaDto> = {}): ReservaDto {
  return {
    id: 7,
    creada_por_usuario_id: 3,
    titulo: 'Cambio de rodamientos',
    motivo: 'Preventivo',
    planificada_para: '2026-12-20T10:00:00Z',
    estado,
    creada_en: '2026-12-01T09:00:00Z',
    items: [
      {
        id: 100,
        repuesto: { id: 1, codigo: 'R-001', nombre: 'Rodamiento' },
        ubicacion: { id: 10, codigo: 'A-01' },
        cantidad: 4,
        cantidad_consumida: 0,
      },
      {
        id: 101,
        repuesto: { id: 2, codigo: 'R-002', nombre: 'Correa' },
        ubicacion: { id: 12, codigo: 'C-03' },
        cantidad: 2,
        cantidad_consumida: 0,
      },
    ],
    ...extra,
  };
}

class ServicioFalso extends ReservasService {
  ejecuciones: { id: number; datos: EjecutarReservaDto }[] = [];
  liberaciones: number[] = [];
  respuestaEjecutar: Observable<ReservaDto> | null = null;
  respuestaLiberar: Observable<ReservaDto> | null = null;

  constructor(private readonly actual: ReservaDto) {
    super();
  }
  listar(): Observable<never> {
    throw new Error('no se usa');
  }
  crear(): Observable<never> {
    throw new Error('no se usa');
  }
  obtenerPorId() {
    return of(this.actual);
  }
  liberar(id: number) {
    this.liberaciones.push(id);
    return this.respuestaLiberar ?? of(reserva('liberada', { liberada_en: '2026-12-02T10:00:00Z' }));
  }
  ejecutar(id: number, datos: EjecutarReservaDto) {
    this.ejecuciones.push({ id, datos });
    return (
      this.respuestaEjecutar ??
      of(
        reserva('ejecutada', {
          ejecutada_en: '2026-12-02T10:00:00Z',
          items: this.actual.items.map((item) => ({
            ...item,
            cantidad_consumida: datos.items.find((c) => c.item_reserva_id === item.id)?.cantidad_consumida ?? 0,
          })),
        }),
      )
    );
  }
}

async function montar(servicio: ServicioFalso, roles = ['encargado_mantenimiento']) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      { provide: ReservasService, useValue: servicio },
      { provide: SessionService, useValue: { roles: signal(roles) } },
      { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => '7' } } } },
    ],
  });
  const fixture = TestBed.createComponent(ReservaDetallePage);
  await fixture.whenStable();
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const boton = (texto: string) =>
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes(texto));
  const tocar = async (texto: string) => {
    boton(texto)!.click();
    await fixture.whenStable();
    fixture.detectChanges();
  };
  const escribir = async (id: string, valor: string) => {
    const input = el.querySelector<HTMLInputElement>(`#${id}`)!;
    input.value = valor;
    input.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    fixture.detectChanges();
  };
  const alertas = () => Array.from(el.querySelectorAll('[role="alert"]')).map((a) => a.textContent ?? '');
  return { fixture, el, boton, tocar, escribir, alertas };
}

describe('ReservaDetallePage · permisos', () => {
  it('el encargado ve ejecutar y liberar en una reserva activa', async () => {
    const { boton } = await montar(new ServicioFalso(reserva('activa')));
    expect(boton('Ejecutar reserva')).toBeTruthy();
    expect(boton('Liberar reserva')).toBeTruthy();
  });

  it('el empleado ve ejecutar pero no liberar (RN-05)', async () => {
    const { boton } = await montar(new ServicioFalso(reserva('activa')), ['empleado_mantenimiento']);
    expect(boton('Ejecutar reserva')).toBeTruthy();
    expect(boton('Liberar reserva')).toBeUndefined();
  });

  it('gerencia consulta pero no opera', async () => {
    const { boton, el } = await montar(new ServicioFalso(reserva('activa')), ['gerencia_administracion']);
    expect(boton('Ejecutar reserva')).toBeUndefined();
    expect(boton('Liberar reserva')).toBeUndefined();
    expect(el.textContent).toContain('Cambio de rodamientos');
  });

  it('una reserva ya ejecutada o liberada no se puede operar', async () => {
    for (const estado of ['ejecutada', 'liberada'] as const) {
      const { boton } = await montar(new ServicioFalso(reserva(estado)));
      expect(boton('Ejecutar reserva'), estado).toBeUndefined();
      expect(boton('Liberar reserva'), estado).toBeUndefined();
      TestBed.resetTestingModule();
    }
  });

  it('muestra las partidas con repuesto, ubicación y cantidades', async () => {
    const { el } = await montar(new ServicioFalso(reserva('activa')));
    expect(el.textContent).toContain('R-001 · Rodamiento');
    expect(el.textContent).toContain('A-01');
    expect(el.textContent).toContain('R-002 · Correa');
  });
});

describe('ReservaDetallePage · ejecutar', () => {
  it('no ejecuta hasta confirmar y propone consumir todo lo reservado', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    const { tocar, el } = await montar(servicio);
    await tocar('Ejecutar reserva');
    expect(servicio.ejecuciones).toHaveLength(0);
    expect(el.querySelector<HTMLInputElement>('#consumo-100')!.value).toBe('4');
    expect(el.querySelector<HTMLInputElement>('#consumo-101')!.value).toBe('2');
  });

  it('envía solo las partidas con consumo y muestra la reserva ejecutada', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    const { tocar, escribir, el, boton } = await montar(servicio);
    await tocar('Ejecutar reserva');
    await escribir('consumo-100', '3');
    await escribir('consumo-101', '0');
    await tocar('Confirmar ejecución');

    expect(servicio.ejecuciones).toEqual([
      { id: 7, datos: { items: [{ item_reserva_id: 100, cantidad_consumida: 3 }] } },
    ]);
    expect(el.textContent).toContain('Ejecutada');
    expect(boton('Ejecutar reserva')).toBeUndefined();
  });

  it('no ejecuta si no se consumió nada', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    const { tocar, escribir, alertas } = await montar(servicio);
    await tocar('Ejecutar reserva');
    await escribir('consumo-100', '0');
    await escribir('consumo-101', '0');
    await tocar('Confirmar ejecución');
    expect(servicio.ejecuciones).toHaveLength(0);
    expect(alertas().join(' ')).toContain('Indicá al menos una cantidad consumida');
  });

  it('no ejecuta si se consume más de lo reservado, o una cantidad negativa o decimal', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    const { tocar, escribir } = await montar(servicio);
    await tocar('Ejecutar reserva');
    for (const valor of ['5', '-1', '1.5']) {
      await escribir('consumo-100', valor);
      await tocar('Confirmar ejecución');
    }
    expect(servicio.ejecuciones).toHaveLength(0);
  });

  it('si el backend rechaza, muestra su mensaje y la reserva sigue activa', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    servicio.respuestaEjecutar = throwError(
      () =>
        new HttpErrorResponse({
          status: 409,
          error: { codigo: 'reserva_no_activa', mensaje: 'La reserva ya no está activa.' },
        }),
    );
    const { tocar, alertas, boton, el } = await montar(servicio);
    await tocar('Ejecutar reserva');
    await tocar('Confirmar ejecución');

    expect(alertas().join(' ')).toContain('La reserva ya no está activa.');
    expect(el.textContent).toContain('Activa');
    expect(boton('Confirmar ejecución')).toBeTruthy();
  });

  it('no ejecuta dos veces mientras espera la respuesta', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    servicio.respuestaEjecutar = new Subject<ReservaDto>().asObservable();
    const { tocar, fixture } = await montar(servicio);
    await tocar('Ejecutar reserva');
    await tocar('Confirmar ejecución');
    (fixture.componentInstance as unknown as { ejecutar(): void }).ejecutar();
    expect(servicio.ejecuciones).toHaveLength(1);
  });

  it('volver sin cambios cierra el panel y no guarda nada', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    const { tocar, boton } = await montar(servicio);
    await tocar('Ejecutar reserva');
    await tocar('Volver sin cambios');
    expect(servicio.ejecuciones).toHaveLength(0);
    expect(boton('Confirmar ejecución')).toBeUndefined();
  });
});

describe('ReservaDetallePage · liberar', () => {
  it('no libera hasta confirmar y luego muestra la reserva liberada', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    const { tocar, el, boton } = await montar(servicio);
    await tocar('Liberar reserva');
    expect(servicio.liberaciones).toEqual([]);

    await tocar('Sí, liberar');
    expect(servicio.liberaciones).toEqual([7]);
    expect(el.textContent).toContain('Liberada');
    expect(boton('Liberar reserva')).toBeUndefined();
  });

  it('si el backend rechaza, muestra su mensaje y no cambia el estado', async () => {
    const servicio = new ServicioFalso(reserva('activa'));
    servicio.respuestaLiberar = throwError(
      () => new HttpErrorResponse({ status: 403, error: { codigo: 'prohibido', mensaje: 'Solo el encargado libera.' } }),
    );
    const { tocar, alertas, el } = await montar(servicio);
    await tocar('Liberar reserva');
    await tocar('Sí, liberar');
    expect(alertas().join(' ')).toContain('Solo el encargado libera.');
    expect(el.textContent).toContain('Activa');
  });
});
