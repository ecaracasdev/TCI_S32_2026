import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Observable, of } from 'rxjs';
import { environment } from '../../../environments/environment';
import { RepuestoDto } from '../repuestos/repuestos.models';
import { RepuestosService } from '../repuestos/repuestos.service';
import { MockReservasService } from './mock-reservas.service';
import { mensajeDe } from './reservas.errores';
import { ReservasHttpService } from './reservas.http.service';
import { ReservaCreateDto, ReservaDto } from './reservas.models';

const URL = `${environment.apiUrl}/api/v0/reservas`;

describe('ReservasHttpService', () => {
  function configurar() {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    return { http: TestBed.inject(HttpTestingController), servicio: TestBed.inject(ReservasHttpService) };
  }

  it('lista con GET /reservas y devuelve los items', () => {
    const { http, servicio } = configurar();
    let recibido: ReservaDto[] = [];
    servicio.listar().subscribe((r) => (recibido = r));
    const peticion = http.expectOne((req) => req.url === URL);
    expect(peticion.request.method).toBe('GET');
    peticion.flush({ items: [{ id: 1 }], total: 1, offset: 0, limit: 100 });
    expect(recibido).toEqual([{ id: 1 }] as ReservaDto[]);
    http.verify();
  });

  it('obtiene una reserva con GET /reservas/{id}', () => {
    const { http, servicio } = configurar();
    servicio.obtenerPorId(5).subscribe();
    const peticion = http.expectOne(`${URL}/5`);
    expect(peticion.request.method).toBe('GET');
    peticion.flush({ id: 5 });
    http.verify();
  });

  it('crea con POST /reservas y el cuerpo recibido', () => {
    const { http, servicio } = configurar();
    const datos: ReservaCreateDto = {
      titulo: 'X',
      planificada_para: '2026-12-20T10:00:00Z',
      items: [{ repuesto_id: 1, ubicacion_id: 2, cantidad: 3 }],
    };
    servicio.crear(datos).subscribe();
    const peticion = http.expectOne(URL);
    expect(peticion.request.method).toBe('POST');
    expect(peticion.request.body).toEqual(datos);
    peticion.flush({ id: 9 }, { status: 201, statusText: 'Created' });
    http.verify();
  });

  it('libera con POST /reservas/{id}/liberacion', () => {
    const { http, servicio } = configurar();
    servicio.liberar(4).subscribe();
    const peticion = http.expectOne(`${URL}/4/liberacion`);
    expect(peticion.request.method).toBe('POST');
    peticion.flush({ id: 4 });
    http.verify();
  });

  it('ejecuta con POST /reservas/{id}/ejecucion y las partidas consumidas', () => {
    const { http, servicio } = configurar();
    const datos = { items: [{ item_reserva_id: 10, cantidad_consumida: 2 }] };
    servicio.ejecutar(4, datos).subscribe();
    const peticion = http.expectOne(`${URL}/4/ejecucion`);
    expect(peticion.request.method).toBe('POST');
    expect(peticion.request.body).toEqual(datos);
    peticion.flush({ id: 4 });
    http.verify();
  });
});

class RepuestosFalso extends RepuestosService {
  listar(): Observable<RepuestoDto[]> {
    return of([
      {
        id: 1,
        codigo: 'R-001',
        nombre: 'Rodamiento',
        stock: [
          { ubicacion_id: 10, ubicacion: { id: 10, codigo: 'A-01' }, cantidad_fisica: 5, cantidad_reservada: 0, cantidad_disponible: 5 },
        ],
      } as unknown as RepuestoDto,
    ]);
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

describe('MockReservasService', () => {
  const datos = (cantidad: number): ReservaCreateDto => ({
    titulo: 'Demo',
    planificada_para: '2026-12-20T10:00:00Z',
    items: [{ repuesto_id: 1, ubicacion_id: 10, cantidad }],
  });

  function servicio() {
    TestBed.configureTestingModule({ providers: [{ provide: RepuestosService, useClass: RepuestosFalso }] });
    return TestBed.inject(MockReservasService);
  }

  it('crea una reserva activa que después aparece en el listado', () => {
    const mock = servicio();
    let creada!: ReservaDto;
    mock.crear(datos(2)).subscribe((r) => (creada = r));
    expect(creada.estado).toBe('activa');
    expect(creada.items[0].repuesto.codigo).toBe('R-001');

    let lista: ReservaDto[] = [];
    mock.listar().subscribe((r) => (lista = r));
    expect(lista.map((r) => r.id)).toEqual([creada.id]);
  });

  it('rechaza reservar más de lo disponible', () => {
    const mock = servicio();
    let error: unknown;
    mock.crear(datos(6)).subscribe({ error: (e) => (error = e) });
    expect(mensajeDe(error, 'x')).toContain('No hay stock disponible suficiente');
  });

  it('una reserva ejecutada o liberada no se puede volver a operar', () => {
    const mock = servicio();
    let creada!: ReservaDto;
    mock.crear(datos(2)).subscribe((r) => (creada = r));
    mock.liberar(creada.id).subscribe();

    let error: unknown;
    mock.liberar(creada.id).subscribe({ error: (e) => (error = e) });
    expect(error).toBeInstanceOf(HttpErrorResponse);
    expect((error as HttpErrorResponse).status).toBe(409);

    error = undefined;
    mock.ejecutar(creada.id, { items: [{ item_reserva_id: creada.items[0].id, cantidad_consumida: 1 }] }).subscribe({
      error: (e) => (error = e),
    });
    expect((error as HttpErrorResponse).status).toBe(409);
  });

  it('ejecutar registra lo consumido', () => {
    const mock = servicio();
    let creada!: ReservaDto;
    mock.crear(datos(4)).subscribe((r) => (creada = r));
    let ejecutada!: ReservaDto;
    mock
      .ejecutar(creada.id, { items: [{ item_reserva_id: creada.items[0].id, cantidad_consumida: 3 }] })
      .subscribe((r) => (ejecutada = r));
    expect(ejecutada.estado).toBe('ejecutada');
    expect(ejecutada.items[0].cantidad_consumida).toBe(3);
  });

  it('ejecutar rechaza consumir más de lo reservado', () => {
    const mock = servicio();
    let creada!: ReservaDto;
    mock.crear(datos(2)).subscribe((r) => (creada = r));
    let error: unknown;
    mock
      .ejecutar(creada.id, { items: [{ item_reserva_id: creada.items[0].id, cantidad_consumida: 3 }] })
      .subscribe({ error: (e) => (error = e) });
    expect(mensajeDe(error, 'x')).toContain('Se consume más de lo reservado');
  });
});

describe('mensajeDe', () => {
  it('usa el mensaje del backend y, si no hay, el texto por defecto', () => {
    const conMensaje = new HttpErrorResponse({ status: 409, error: { codigo: 'c', mensaje: 'Mensaje del backend' } });
    expect(mensajeDe(conMensaje, 'defecto')).toBe('Mensaje del backend');
    expect(mensajeDe(new HttpErrorResponse({ status: 500 }), 'defecto')).toBe('defecto');
    expect(mensajeDe(new Error('x'), 'defecto')).toBe('defecto');
  });
});
