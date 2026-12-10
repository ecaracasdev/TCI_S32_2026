import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { environment } from '../../../environments/environment';
import { MockPedidosCompraService } from './mock-pedidos-compra.service';
import { PedidosCompraHttpService } from './pedidos-compra.http.service';
import { PedidoCompraCreateDto, PedidoCompraDto } from './pedidos-compra.models';

const DATOS: PedidoCompraCreateDto = {
  urgencia: 'urgente',
  motivo: 'Faltante',
  items: [{ repuesto_id: 1, cantidad_solicitada: 5 }],
};

function configurar() {
  TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
  return TestBed.inject(HttpTestingController);
}

describe('PedidosCompraHttpService · crear', () => {
  it('hace POST a /api/v0/pedidos-compra con el cuerpo del pedido y devuelve el pedido guardado', () => {
    const http = configurar();
    const servicio = TestBed.inject(PedidosCompraHttpService);
    let recibido: PedidoCompraDto | undefined;

    servicio.crear(DATOS).subscribe((pedido) => (recibido = pedido));

    const pedido = { id: 501, estado: 'creado' } as PedidoCompraDto;
    const peticion = http.expectOne(`${environment.apiUrl}/api/v0/pedidos-compra`);
    expect(peticion.request.method).toBe('POST');
    expect(peticion.request.body).toEqual(DATOS);
    peticion.flush(pedido, { status: 201, statusText: 'Created' });

    expect(recibido).toEqual(pedido);
    http.verify();
  });

  it('propaga el error del backend en vez de devolver un pedido', () => {
    const http = configurar();
    const servicio = TestBed.inject(PedidosCompraHttpService);
    let status: number | undefined;
    let pedido: PedidoCompraDto | undefined;

    servicio.crear(DATOS).subscribe({
      next: (p) => (pedido = p),
      error: (error) => (status = error.status),
    });

    http
      .expectOne(`${environment.apiUrl}/api/v0/pedidos-compra`)
      .flush({ codigo: 'repuesto_inexistente', mensaje: 'No existe' }, { status: 404, statusText: 'Not Found' });

    expect(status).toBe(404);
    expect(pedido).toBeUndefined();
  });
});

describe('MockPedidosCompraService · crear', () => {
  it('devuelve un pedido nuevo en estado creado, con las partidas pedidas, y se puede volver a abrir', () => {
    const http = configurar();
    const servicio = TestBed.inject(MockPedidosCompraService);
    let creado: PedidoCompraDto | undefined;
    let abierto: PedidoCompraDto | undefined;

    servicio.crear(DATOS).subscribe((pedido) => (creado = pedido));

    expect(creado?.estado).toBe('creado');
    expect(creado?.origen).toBe('manual');
    expect(creado?.urgencia).toBe('urgente');
    expect(creado?.items?.map((i) => [i.repuesto.id, i.cantidad_solicitada])).toEqual([[1, 5]]);

    servicio.obtenerPorId(creado!.id).subscribe((pedido) => (abierto = pedido));
    http.expectOne('mock/pedidos-compra.json').flush({ items: [], total: 0, offset: 0, limit: 50 });
    expect(abierto?.id).toBe(creado?.id);
  });

  it('cada pedido creado recibe un id distinto', () => {
    configurar();
    const servicio = TestBed.inject(MockPedidosCompraService);
    const ids: number[] = [];

    servicio.crear(DATOS).subscribe((pedido) => ids.push(pedido.id));
    servicio.crear(DATOS).subscribe((pedido) => ids.push(pedido.id));

    expect(new Set(ids).size).toBe(2);
  });
});
