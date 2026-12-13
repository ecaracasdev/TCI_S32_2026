import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { Observable, of, throwError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { SessionService } from '../../core/auth/session.service';
import { MockRepuestosService } from './mock-repuestos.service';
import { MovimientoStockDto, RepuestoDto } from './repuestos.models';
import { RepuestosHttpService } from './repuestos.http.service';
import { RepuestosService } from './repuestos.service';
import { RepuestoDetallePage } from './repuesto-detalle.page';

const REPUESTO = {
  id: 142,
  codigo: 'REP-00142',
  nombre: 'Rodamiento',
  stock_minimo: 2,
  activo: true,
  stock: [],
  stock_fisico_total: 5,
  stock_reservado_total: 0,
  stock_disponible_total: 5,
  maquinas_compatibles: [],
} as unknown as RepuestoDto;

function mov(id: number, tipo: MovimientoStockDto['tipo_movimiento'], extra: Partial<MovimientoStockDto> = {}) {
  return {
    id,
    repuesto: { id: 142, codigo: 'REP-00142', nombre: 'Rodamiento' },
    ubicacion: { id: 1, codigo: 'A-03-12' },
    tipo_movimiento: tipo,
    cantidad: 1,
    variacion_fisica: 0,
    variacion_reservada: 0,
    realizado_por_usuario_id: 2,
    ocurrido_en: '2026-11-05T10:20:00Z',
    motivo: null,
    ...extra,
  } as MovimientoStockDto;
}

const HISTORIA = [
  mov(4, 'consumo', { variacion_fisica: -1, reparacion_id: 4 }),
  mov(3, 'liberacion', { variacion_reservada: -1, reserva_id: 2 }),
  mov(2, 'reserva', { variacion_reservada: 2, reserva_id: 2 }),
  mov(1, 'recepcion_compra', { cantidad: 5, variacion_fisica: 5, pedido_compra_id: 101 }),
];

class ServicioFalso extends RepuestosService {
  consultas: number[] = [];
  constructor(public respuestas: Observable<MovimientoStockDto[]>[]) {
    super();
  }
  obtener() {
    return of(REPUESTO);
  }
  listarMovimientos(id: number) {
    this.consultas.push(id);
    return this.respuestas.shift() ?? throwError(() => new Error('sin respuesta preparada'));
  }
  listar(): Observable<never> {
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
}

async function montar(servicio: ServicioFalso, roles = ['encargado_mantenimiento']) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      { provide: RepuestosService, useValue: servicio },
      { provide: SessionService, useValue: { roles: signal(roles) } },
      { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => '142' } } } },
    ],
  });
  const fixture = TestBed.createComponent(RepuestoDetallePage);
  await fixture.whenStable();
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const historia = () => el.querySelector('#historia-titulo')!.closest('section')! as HTMLElement;
  const enlaces = () => Array.from(historia().querySelectorAll('a')).map((a) => a.getAttribute('href'));
  return { fixture, el, historia, enlaces };
}

describe('RepuestoDetallePage · historia del repuesto', () => {
  it('pide la historia del repuesto que se está viendo', async () => {
    const servicio = new ServicioFalso([of(HISTORIA)]);
    await montar(servicio);
    expect(servicio.consultas).toEqual([142]);
  });

  it('muestra cada movimiento con su tipo y lo que cambió en el stock', async () => {
    const { historia } = await montar(new ServicioFalso([of(HISTORIA)]));
    const texto = historia().textContent ?? '';
    expect(texto).toContain('Recepción de compra');
    expect(texto).toContain('+5');
    expect(texto).toContain('Consumo');
    expect(texto).toContain('-1');
    expect(texto).toContain('+2 reservado');
    expect(texto).toContain('-1 reservado');
    expect(texto).toContain('A-03-12');
    expect(historia().querySelectorAll('li')).toHaveLength(4);
  });

  it('enlaza la recepción con su pedido de compra para quien puede consultarlos', async () => {
    const { enlaces } = await montar(new ServicioFalso([of(HISTORIA)]), ['encargado_mantenimiento']);
    expect(enlaces()).toContain('/pedidos-compra/101');
  });

  it('el empleado ve el número del pedido pero sin enlace, porque no tiene esa pantalla', async () => {
    const { historia, enlaces } = await montar(new ServicioFalso([of(HISTORIA)]), ['empleado_mantenimiento']);
    expect(historia().textContent).toContain('Pedido de compra #101');
    expect(enlaces()).not.toContain('/pedidos-compra/101');
  });

  it('enlaza las reservas y muestra la reparación como texto', async () => {
    const { historia, enlaces } = await montar(new ServicioFalso([of(HISTORIA)]));
    expect(enlaces().filter((href) => href === '/reservas/2')).toHaveLength(2);
    expect(historia().textContent).toContain('Reparación #4');
  });

  it('avisa cuando el repuesto todavía no tiene movimientos', async () => {
    const { historia } = await montar(new ServicioFalso([of([])]));
    expect(historia().textContent).toContain('Este repuesto todavía no tiene movimientos.');
  });

  it('si falla la historia lo avisa, el resto de la ficha se sigue viendo y se puede reintentar', async () => {
    const servicio = new ServicioFalso([throwError(() => new Error('caído')), of(HISTORIA)]);
    const { fixture, el, historia } = await montar(servicio);
    expect(historia().querySelector('[role="alert"]')?.textContent).toContain('No se pudo cargar la historia');
    expect(el.textContent).toContain('Rodamiento');

    Array.from(historia().querySelectorAll('button')).find((b) => b.textContent?.includes('Reintentar'))!.click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(servicio.consultas).toEqual([142, 142]);
    expect(historia().textContent).toContain('Recepción de compra');
    expect(historia().querySelector('[role="alert"]')).toBeNull();
  });
});

describe('RepuestosHttpService · listarMovimientos', () => {
  it('pide GET /stock/movimientos filtrado por el repuesto y devuelve los items', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const http = TestBed.inject(HttpTestingController);
    let recibido: MovimientoStockDto[] = [];
    TestBed.inject(RepuestosHttpService)
      .listarMovimientos(142)
      .subscribe((items) => (recibido = items));

    const peticion = http.expectOne((req) => req.url === `${environment.apiUrl}/api/v0/stock/movimientos`);
    expect(peticion.request.method).toBe('GET');
    expect(peticion.request.params.get('repuesto_id')).toBe('142');
    peticion.flush({ items: HISTORIA, total: 4, offset: 0, limit: 100 });
    expect(recibido).toEqual(HISTORIA);
    http.verify();
  });
});

describe('MockRepuestosService · listarMovimientos', () => {
  it('devuelve solo los movimientos del repuesto pedido', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const http = TestBed.inject(HttpTestingController);
    let recibido: MovimientoStockDto[] = [];
    TestBed.inject(MockRepuestosService)
      .listarMovimientos(142)
      .subscribe((items) => (recibido = items));
    http.expectOne('mock/movimientos.json').flush({ items: [mov(1, 'consumo'), { ...mov(2, 'consumo'), repuesto: { id: 87, codigo: 'x', nombre: 'y' } }] });
    expect(recibido.map((m) => m.id)).toEqual([1]);
    http.verify();
  });
});
