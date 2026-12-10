import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Observable, Subject, of, throwError } from 'rxjs';
import { RepuestoDto } from '../repuestos/repuestos.models';
import { RepuestosService } from '../repuestos/repuestos.service';
import { ReservaCreateDto, ReservaDto } from './reservas.models';
import { ReservasService } from './reservas.service';
import { ReservaNuevaPage } from './reserva-nueva.page';

const RODAMIENTO = {
  id: 1,
  codigo: 'R-001',
  nombre: 'Rodamiento',
  activo: true,
  stock: [
    { ubicacion_id: 10, ubicacion: { id: 10, codigo: 'A-01' }, cantidad_fisica: 8, cantidad_reservada: 3, cantidad_disponible: 5 },
    { ubicacion_id: 11, ubicacion: { id: 11, codigo: 'B-02' }, cantidad_fisica: 2, cantidad_reservada: 2, cantidad_disponible: 0 },
  ],
} as unknown as RepuestoDto;

const CORREA = {
  id: 2,
  codigo: 'R-002',
  nombre: 'Correa',
  activo: true,
  stock: [
    { ubicacion_id: 12, ubicacion: { id: 12, codigo: 'C-03' }, cantidad_fisica: 4, cantidad_reservada: 0, cantidad_disponible: 4 },
  ],
} as unknown as RepuestoDto;

const SIN_STOCK = {
  id: 3,
  codigo: 'R-003',
  nombre: 'Sello',
  activo: true,
  stock: [
    { ubicacion_id: 10, ubicacion: { id: 10, codigo: 'A-01' }, cantidad_fisica: 1, cantidad_reservada: 1, cantidad_disponible: 0 },
  ],
} as unknown as RepuestoDto;

const INACTIVO = { ...CORREA, id: 4, codigo: 'R-004', nombre: 'Inactivo', activo: false } as RepuestoDto;

class RepuestosFalso extends RepuestosService {
  listar() {
    return of([RODAMIENTO, CORREA, SIN_STOCK, INACTIVO]);
  }
  obtener(): Observable<never> {
    throw new Error('no se usa');
  }
  crear(): Observable<never> {
    throw new Error('no se usa');
  }
  actualizar(): Observable<never> {
    throw new Error('no se usa');
  }
  listarUbicaciones(): Observable<never> {
    throw new Error('no se usa');
  }
  crearUbicacion(): Observable<never> {
    throw new Error('no se usa');
  }
  listarMovimientos(): Observable<never> {
    throw new Error('no se usa');
  }
}

class ReservasFalso extends ReservasService {
  llamadas: ReservaCreateDto[] = [];
  constructor(private respuestas: Observable<ReservaDto>[]) {
    super();
  }
  crear(datos: ReservaCreateDto) {
    this.llamadas.push(datos);
    return this.respuestas.shift() ?? throwError(() => new Error('sin respuesta preparada'));
  }
  listar(): Observable<never> {
    throw new Error('no se usa');
  }
  obtenerPorId(): Observable<never> {
    throw new Error('no se usa');
  }
  liberar(): Observable<never> {
    throw new Error('no se usa');
  }
  ejecutar(): Observable<never> {
    throw new Error('no se usa');
  }
}

const guardada = (id: number) => of({ id, estado: 'activa', items: [] } as unknown as ReservaDto);

async function actualizar(fixture: ComponentFixture<ReservaNuevaPage>) {
  fixture.detectChanges();
  await fixture.whenStable();
  fixture.detectChanges();
}

async function montar(servicio: ReservasFalso) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      { provide: RepuestosService, useClass: RepuestosFalso },
      { provide: ReservasService, useValue: servicio },
    ],
  });
  const navegar = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
  const fixture = TestBed.createComponent(ReservaNuevaPage);
  await actualizar(fixture);
  const el = fixture.nativeElement as HTMLElement;

  const campo = <T extends HTMLElement>(id: string) => el.querySelector<T>(`#${id}`)!;
  const escribir = async (id: string, valor: string) => {
    const input = campo<HTMLInputElement>(id);
    input.value = valor;
    input.dispatchEvent(new Event('input'));
    await actualizar(fixture);
  };
  const elegir = async (id: string, valor: string) => {
    const select = campo<HTMLSelectElement>(id);
    select.value = valor;
    select.dispatchEvent(new Event('change'));
    await actualizar(fixture);
  };
  const crear = async () => {
    Array.from(el.querySelectorAll('button'))
      .find((b) => b.textContent?.includes('Crear reserva'))!
      .click();
    await actualizar(fixture);
  };
  const agregar = async () => {
    Array.from(el.querySelectorAll('button'))
      .find((b) => b.textContent?.includes('Agregar repuesto'))!
      .click();
    await actualizar(fixture);
  };
  const alertas = () => Array.from(el.querySelectorAll('[role="alert"]')).map((a) => a.textContent ?? '');

  /** Llena un formulario válido con una partida: Rodamiento en A-01, 3 unidades. */
  const llenarValido = async () => {
    await escribir('titulo', ' Cambio de rodamientos ');
    await escribir('motivo', 'Mantenimiento preventivo');
    await escribir('fecha', '2026-12-20T10:00');
    await elegir('repuesto-1', '1');
    await elegir('ubicacion-1', '10');
    await escribir('cantidad-1', '3');
  };
  return { fixture, el, escribir, elegir, crear, agregar, alertas, navegar, llenarValido, campo };
}

describe('ReservaNuevaPage', () => {
  it('ofrece solo repuestos activos con stock disponible y, de cada uno, solo ubicaciones con disponible', async () => {
    const { el, elegir, campo } = await montar(new ReservasFalso([]));
    const opciones = Array.from(campo<HTMLSelectElement>('repuesto-1').options).map((o) => o.textContent?.trim());
    expect(opciones.join('|')).toContain('R-001 · Rodamiento');
    expect(opciones.join('|')).toContain('R-002 · Correa');
    expect(opciones.join('|')).not.toContain('Sello');
    expect(opciones.join('|')).not.toContain('Inactivo');

    await elegir('repuesto-1', '1');
    const ubicaciones = Array.from(campo<HTMLSelectElement>('ubicacion-1').options).map((o) => o.textContent?.trim());
    expect(ubicaciones.join('|')).toContain('A-01');
    expect(ubicaciones.join('|')).not.toContain('B-02');
    expect(el.textContent).toContain('5');
  });

  it('con un formulario válido guarda título, fecha, motivo y partidas y abre la reserva creada', async () => {
    const servicio = new ReservasFalso([guardada(77)]);
    const { crear, llenarValido, navegar } = await montar(servicio);
    await llenarValido();
    await crear();

    expect(servicio.llamadas).toHaveLength(1);
    expect(servicio.llamadas[0]).toEqual({
      titulo: 'Cambio de rodamientos',
      motivo: 'Mantenimiento preventivo',
      planificada_para: new Date('2026-12-20T10:00').toISOString(),
      items: [{ repuesto_id: 1, ubicacion_id: 10, cantidad: 3 }],
    });
    expect(navegar).toHaveBeenCalledWith(['/reservas', 77]);
  });

  it('el motivo vacío se envía como null', async () => {
    const servicio = new ReservasFalso([guardada(1)]);
    const { crear, llenarValido, escribir } = await montar(servicio);
    await llenarValido();
    await escribir('motivo', '   ');
    await crear();
    expect(servicio.llamadas[0].motivo).toBeNull();
  });

  it('no guarda nada si falta el título o la fecha', async () => {
    const servicio = new ReservasFalso([]);
    const { crear, alertas, elegir, escribir } = await montar(servicio);
    await elegir('repuesto-1', '1');
    await elegir('ubicacion-1', '10');
    await crear();

    expect(servicio.llamadas).toHaveLength(0);
    expect(alertas().join(' ')).toContain('El título es obligatorio.');
    expect(alertas().join(' ')).toContain('La fecha planificada es obligatoria.');

    await escribir('titulo', 'Algo');
    await crear();
    expect(servicio.llamadas).toHaveLength(0);
    expect(alertas().join(' ')).not.toContain('El título es obligatorio.');
  });

  it('no guarda si la partida está incompleta', async () => {
    const servicio = new ReservasFalso([]);
    const { crear, alertas, escribir } = await montar(servicio);
    await escribir('titulo', 'Algo');
    await escribir('fecha', '2026-12-20T10:00');
    await crear();
    expect(servicio.llamadas).toHaveLength(0);
    expect(alertas().join(' ')).toContain('Completá repuesto, ubicación y una cantidad válida');
  });

  it('no guarda si la cantidad supera lo disponible', async () => {
    const servicio = new ReservasFalso([]);
    const { crear, alertas, llenarValido, escribir } = await montar(servicio);
    await llenarValido();
    await escribir('cantidad-1', '6');
    await crear();
    expect(servicio.llamadas).toHaveLength(0);
    expect(alertas().join(' ')).toContain('La cantidad supera lo disponible');
  });

  it('no guarda si la cantidad es cero o decimal', async () => {
    const servicio = new ReservasFalso([]);
    const { crear, llenarValido, escribir } = await montar(servicio);
    await llenarValido();
    await escribir('cantidad-1', '0');
    await crear();
    await escribir('cantidad-1', '1.5');
    await crear();
    expect(servicio.llamadas).toHaveLength(0);
  });

  it('no guarda dos partidas del mismo repuesto y ubicación', async () => {
    const servicio = new ReservasFalso([]);
    const { crear, alertas, llenarValido, agregar, elegir } = await montar(servicio);
    await llenarValido();
    await agregar();
    await elegir('repuesto-2', '1');
    await elegir('ubicacion-2', '10');
    await crear();
    expect(servicio.llamadas).toHaveLength(0);
    expect(alertas().join(' ')).toContain('No repitas el mismo repuesto y ubicación');
  });

  it('guarda varias partidas distintas en una sola reserva', async () => {
    const servicio = new ReservasFalso([guardada(5)]);
    const { crear, llenarValido, agregar, elegir } = await montar(servicio);
    await llenarValido();
    await agregar();
    await elegir('repuesto-2', '2');
    await crear();
    expect(servicio.llamadas[0].items).toEqual([
      { repuesto_id: 1, ubicacion_id: 10, cantidad: 3 },
      { repuesto_id: 2, ubicacion_id: 12, cantidad: 1 },
    ]);
  });

  it('si el backend rechaza, muestra su mensaje, no navega y permite reintentar', async () => {
    const rechazo = throwError(
      () =>
        new HttpErrorResponse({
          status: 409,
          error: { codigo: 'stock_insuficiente', mensaje: 'No hay stock disponible suficiente.' },
        }),
    );
    const servicio = new ReservasFalso([rechazo, guardada(9)]);
    const { crear, llenarValido, alertas, navegar } = await montar(servicio);
    await llenarValido();
    await crear();

    expect(alertas().join(' ')).toContain('No hay stock disponible suficiente.');
    expect(navegar).not.toHaveBeenCalled();

    await crear();
    expect(servicio.llamadas).toHaveLength(2);
    expect(alertas().join(' ')).not.toContain('No hay stock disponible suficiente.');
    expect(navegar).toHaveBeenCalledWith(['/reservas', 9]);
  });

  it('ante un error sin mensaje muestra el texto genérico', async () => {
    const servicio = new ReservasFalso([throwError(() => new Error('caído'))]);
    const { crear, llenarValido, alertas, navegar } = await montar(servicio);
    await llenarValido();
    await crear();
    expect(alertas().join(' ')).toContain('No se pudo crear la reserva. No se apartó nada.');
    expect(navegar).not.toHaveBeenCalled();
  });

  it('no envía dos veces mientras guarda', async () => {
    const pendiente = new Subject<ReservaDto>();
    const servicio = new ReservasFalso([pendiente.asObservable()]);
    const { fixture, el, crear, llenarValido } = await montar(servicio);
    await llenarValido();
    await crear();
    // El botón queda deshabilitado; además se llama al método directo para probar la guarda.
    (fixture.componentInstance as unknown as { crear(): void }).crear();
    await actualizar(fixture);
    expect(servicio.llamadas).toHaveLength(1);
    const boton = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes('Creando'))!;
    expect(boton.disabled).toBe(true);
  });

  it('no deja quitar la única partida', async () => {
    const { el } = await montar(new ReservasFalso([]));
    const quitar = Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes('Quitar'))!;
    expect(quitar.disabled).toBe(true);
  });
});
