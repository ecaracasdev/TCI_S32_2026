import { HttpErrorResponse } from '@angular/common/http';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideIcons } from '@ng-icons/core';
import { Router, provideRouter } from '@angular/router';
import { Observable, Subject, of, throwError } from 'rxjs';
import {
  PedidoCompraCreateDto,
  PedidoCompraDto,
} from '../pedidos-compra/pedidos-compra.models';
import { PedidosCompraService } from '../pedidos-compra/pedidos-compra.service';
import { RepuestoDto } from '../repuestos/repuestos.models';
import { SessionService } from '../../core/auth/session.service';
import { UI_ICON_SET } from '../../shared/ui/icon';
import { RepuestosService } from '../repuestos/repuestos.service';
import { COMPRAS_CONFIG } from './compras.config';
import { ComprasPage } from './compras.page';

const SIN_STOCK = {
  id: 1,
  codigo: 'R-001',
  nombre: 'Rodamiento',
  stock_minimo: 5,
  stock_disponible_total: 0,
  activo: true,
} as RepuestoDto;

const BAJO_MINIMO = {
  id: 2,
  codigo: 'R-002',
  nombre: 'Correa',
  stock_minimo: 4,
  stock_disponible_total: 3,
  activo: true,
} as RepuestoDto;

class RepuestosFalso extends RepuestosService {
  listar() {
    return of([SIN_STOCK, BAJO_MINIMO]);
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
  listarMovimientos() {
  return of([]);
  }
}

/** Devuelve, en orden, una respuesta por cada llamada a crear() y guarda lo que recibió. */
class PedidosFalso extends PedidosCompraService {
  llamadas: PedidoCompraCreateDto[] = [];

  constructor(private respuestas: Observable<PedidoCompraDto>[]) {
    super();
  }

  crear(datos: PedidoCompraCreateDto) {
    this.llamadas.push(datos);
    return this.respuestas.shift() ?? throwError(() => new Error('sin respuesta preparada'));
  }
  listar(): Observable<never> {
    throw new Error('no se usa');
  }
  obtenerPorId(): Observable<never> {
    throw new Error('no se usa');
  }
  listarUbicaciones(): Observable<never> {
    throw new Error('no se usa');
  }
  aprobar(): Observable<never> {
    throw new Error('no se usa');
  }
  cancelar(): Observable<never> {
    throw new Error('no se usa');
  }
  registrarRecepcion(): Observable<never> {
    throw new Error('no se usa');
  }
}

const pedidoGuardado = (id: number) => of({ id, estado: 'creado' } as PedidoCompraDto);

async function actualizar(fixture: ComponentFixture<ComprasPage>) {
  fixture.detectChanges();
  await fixture.whenStable();
  fixture.detectChanges();
}

async function montar(pedidos: PedidosFalso, roles = ['encargado_mantenimiento']) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      provideIcons(UI_ICON_SET),
      { provide: SessionService, useValue: { roles: signal(roles) } },
      { provide: RepuestosService, useClass: RepuestosFalso },
      { provide: PedidosCompraService, useValue: pedidos },
    ],
  });
  const navegar = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
  const fixture = TestBed.createComponent(ComprasPage);
  await actualizar(fixture);
  const el = fixture.nativeElement as HTMLElement;

  const boton = (texto: string) =>
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes(texto));
  const tocar = async (texto: string) => {
    boton(texto)!.click();
    await actualizar(fixture);
  };
  /** Tilda o destilda el repuesto de la fila `fila` (0 es el primero) de la pestaña abierta. */
  const marcar = async (fila: number, valor: boolean) => {
    const casilla = el.querySelectorAll<HTMLInputElement>('tbody input[type="checkbox"]')[fila];
    casilla.checked = valor;
    casilla.dispatchEvent(new Event('change'));
    await actualizar(fixture);
  };
  /** La pantalla arranca con tildados los repuestos sin stock o bajo mínimo; esto los destilda. */
  const destildarTodo = async () => {
    await tocar(COMPRAS_CONFIG.filtros.sinStock);
    await marcar(0, false);
    await tocar(COMPRAS_CONFIG.filtros.bajoMinimo);
    await marcar(0, false);
  };
  return { fixture, el, boton, tocar, marcar, destildarTodo, navegar };
}

describe('ComprasPage · generar el pedido de compra', () => {
  it('no deja generar la orden mientras no haya repuestos seleccionados', async () => {
    const { boton, destildarTodo } = await montar(new PedidosFalso([]));
    expect((boton(COMPRAS_CONFIG.generar) as HTMLButtonElement).disabled).toBe(false); // arranca con los faltantes tildados

    await destildarTodo();

    expect((boton(COMPRAS_CONFIG.generar) as HTMLButtonElement).disabled).toBe(true);
  });

  it('al confirmar guarda el pedido con sus líneas y urgencia, y abre el pedido creado', async () => {
    const pedidos = new PedidosFalso([pedidoGuardado(501)]);
    const { tocar, boton, navegar, fixture } = await montar(pedidos);

    // Arrancan tildados Rodamiento (sin stock, sugerido 5) y Correa (bajo mínimo, sugerido 1).
    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);

    expect(pedidos.llamadas).toEqual([
      {
        urgencia: 'urgente',
        motivo: COMPRAS_CONFIG.motivoPedido,
        items: [
          { repuesto_id: 1, cantidad_solicitada: 5 },
          { repuesto_id: 2, cantidad_solicitada: 1 },
        ],
      },
    ]);
    expect(navegar).toHaveBeenCalledWith(['/pedidos-compra', 501]);
    expect(boton(COMPRAS_CONFIG.resumen.confirmar)).toBeUndefined();
    expect(fixture.componentInstance['totalSeleccionados']()).toBe(0); // la selección ya se usó
  });

  it('solo envía los repuestos tildados y usa urgencia normal si ninguno está sin stock', async () => {
    const pedidos = new PedidosFalso([pedidoGuardado(502)]);
    const { tocar, marcar } = await montar(pedidos);

    await marcar(0, false); // destilda Rodamiento (sin stock); queda solo Correa (bajo mínimo)
    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);

    expect(pedidos.llamadas[0].urgencia).toBe('normal');
    expect(pedidos.llamadas[0].items).toEqual([{ repuesto_id: 2, cantidad_solicitada: 1 }]);
  });

  it('si el backend rechaza el pedido muestra el error, no abre nada y deja el resumen abierto', async () => {
    const rechazo = throwError(
      () =>
        new HttpErrorResponse({
          status: 409,
          error: { codigo: 'estado_pedido_invalido', mensaje: 'Mensaje del backend' },
        }),
    );
    const { tocar, boton, el, navegar, fixture } = await montar(new PedidosFalso([rechazo]));

    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);

    const alerta = el.querySelector('[role="alert"]');
    expect(alerta?.textContent).toContain(COMPRAS_CONFIG.errorGuardar);
    expect(alerta?.textContent).toContain('Mensaje del backend');
    expect(navegar).not.toHaveBeenCalled();
    expect(boton(COMPRAS_CONFIG.resumen.confirmar)).toBeTruthy(); // el resumen sigue abierto
    expect(fixture.componentInstance['totalSeleccionados']()).toBe(2); // la selección se conserva
  });

  it('sin mensaje del backend muestra el texto genérico y conserva la selección', async () => {
    const caido = throwError(() => new Error('sin conexión'));
    const { tocar, el, fixture } = await montar(new PedidosFalso([caido]));

    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);

    expect(el.querySelector('[role="alert"]')?.textContent?.trim()).toBe(COMPRAS_CONFIG.errorGuardar);
    expect(fixture.componentInstance['totalSeleccionados']()).toBe(2);
  });

  it('mientras guarda bloquea los botones y no crea dos pedidos aunque se vuelva a confirmar', async () => {
    const pendiente = new Subject<PedidoCompraDto>();
    const pedidos = new PedidosFalso([pendiente]);
    const { tocar, boton, fixture } = await montar(pedidos);

    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);
    fixture.componentInstance['confirmar'](); // un segundo intento (por ejemplo, Enter o doble clic)
    await actualizar(fixture);

    expect(pedidos.llamadas).toHaveLength(1);
    expect((boton(COMPRAS_CONFIG.resumen.guardando) as HTMLButtonElement).disabled).toBe(true);
    expect((boton(COMPRAS_CONFIG.resumen.cancelar) as HTMLButtonElement).disabled).toBe(true);
  });

  it('mientras guarda no se puede cerrar el resumen con la ✕', async () => {
    const pendiente = new Subject<PedidoCompraDto>();
    const { tocar, boton } = await montar(new PedidosFalso([pendiente]));

    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);
    await tocar('✕');

    expect(boton(COMPRAS_CONFIG.resumen.guardando)).toBeTruthy(); // el resumen sigue abierto
  });

  it('después de un error se puede volver a confirmar: el error desaparece al reintentar y entonces sí se guarda', async () => {
    const segundoIntento = new Subject<PedidoCompraDto>();
    const pedidos = new PedidosFalso([throwError(() => new Error('falló')), segundoIntento]);
    const { tocar, el, navegar, fixture } = await montar(pedidos);

    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);
    expect(el.querySelector('[role="alert"]')).toBeTruthy();

    await tocar(COMPRAS_CONFIG.resumen.confirmar);
    expect(el.querySelector('[role="alert"]')).toBeNull(); // mientras reintenta ya no se ve el error viejo
    expect(navegar).not.toHaveBeenCalled();

    segundoIntento.next({ id: 503, estado: 'creado' } as PedidoCompraDto);
    await actualizar(fixture);

    expect(pedidos.llamadas).toHaveLength(2);
    expect(navegar).toHaveBeenCalledWith(['/pedidos-compra', 503]);
  });

  it('el empleado, que no tiene la pantalla de pedidos, ve el aviso con el número en vez de ser redirigido', async () => {
    const pedidos = new PedidosFalso([pedidoGuardado(504)]);
    const { tocar, el, navegar, boton } = await montar(pedidos, ['empleado_mantenimiento']);

    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.confirmar);

    expect(pedidos.llamadas).toHaveLength(1);
    expect(navegar).not.toHaveBeenCalled();
    expect(el.querySelector('[role="status"]')?.textContent).toContain(COMPRAS_CONFIG.pedidoCreado(504));
    expect(boton(COMPRAS_CONFIG.resumen.confirmar)).toBeUndefined();
  });

  it('gerencia es solo lectura: no ve el botón para generar la orden', async () => {
    const { boton } = await montar(new PedidosFalso([]), ['gerencia_administracion']);
    expect(boton(COMPRAS_CONFIG.generar)).toBeUndefined();
  });

  it('cancelar el resumen no guarda nada', async () => {
    const pedidos = new PedidosFalso([]);
    const { tocar, boton } = await montar(pedidos);

    await tocar(COMPRAS_CONFIG.generar);
    await tocar(COMPRAS_CONFIG.resumen.cancelar);

    expect(pedidos.llamadas).toHaveLength(0);
    expect(boton(COMPRAS_CONFIG.resumen.confirmar)).toBeUndefined();
  });
});
