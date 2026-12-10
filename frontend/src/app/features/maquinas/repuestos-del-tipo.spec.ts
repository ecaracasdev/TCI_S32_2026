import { provideHttpClient, HttpErrorResponse } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { Observable, Subject, of, throwError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { SessionService } from '../../core/auth/session.service';
import { RepuestoDto } from '../repuestos/repuestos.models';
import { RepuestosService } from '../repuestos/repuestos.service';
import { MaquinaDetallePage } from './maquina-detalle.page';
import { MaquinasHttpService } from './maquinas.http.service';
import { MaquinasPage } from './maquinas.page';
import { MaquinaDto, RepuestoDeTipoCreateDto, RepuestoDeTipoDto, TipoMaquinaDto } from './maquinas.models';
import { MaquinasService } from './maquinas.service';
import { MockMaquinasService } from './mock-maquinas.service';

const MAQUINA = {
  id: 7,
  codigo: 'MAQ-1',
  tipo_maquina_id: 5,
  tipo_maquina: { id: 5, nombre: 'Prensa' },
  estado: 'operativa',
  creado_en: '2026-12-01T10:00:00Z',
} as MaquinaDto;

const repuesto = (id: number) => ({ id, codigo: `R-00${id}`, nombre: `Repuesto ${id}`, activo: true }) as unknown as RepuestoDto;
const entrada = (id: number, minima: number): RepuestoDeTipoDto => ({
  repuesto: { id, codigo: `R-00${id}`, nombre: `Repuesto ${id}` },
  cantidad_minima: minima,
});

class MaquinasFalso extends MaquinasService {
  reemplazos: { tipoId: number; items: RepuestoDeTipoCreateDto[] }[] = [];
  tiposCreados: { nombre: string; repuestos?: RepuestoDeTipoCreateDto[] }[] = [];
  consultas = 0;
  tiposConsultados: number[] = [];
  respuestaReemplazo: Observable<RepuestoDeTipoDto[]> | null = null;

  constructor(public listas: Observable<RepuestoDeTipoDto[]>[]) {
    super();
  }
  listar() {
    return of([MAQUINA]);
  }
  obtenerPorId() {
    return of(MAQUINA);
  }
  listarTipos() {
    return of([{ id: 5, nombre: 'Prensa', activo: true } as TipoMaquinaDto]);
  }
  crearTipo(nombre: string, repuestos?: RepuestoDeTipoCreateDto[]) {
    this.tiposCreados.push({ nombre, repuestos });
    return of({ id: 6, nombre, activo: true } as TipoMaquinaDto);
  }
  listarRepuestosDeTipo(tipoId: number) {
    this.consultas++;
    this.tiposConsultados.push(tipoId);
    return this.listas.shift() ?? throwError(() => new Error('sin respuesta preparada'));
  }
  reemplazarRepuestosDeTipo(tipoId: number, items: RepuestoDeTipoCreateDto[]) {
    this.reemplazos.push({ tipoId, items });
    return this.respuestaReemplazo ?? of(items.map((i) => entrada(i.repuesto_id, i.cantidad_minima)));
  }
  crear(): Observable<never> {
    throw new Error('no se usa');
  }
  actualizar(): Observable<never> {
    throw new Error('no se usa');
  }
}

class RepuestosFalso extends RepuestosService {
  listar() {
    return of([repuesto(1), repuesto(2), repuesto(3)]);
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

async function montarDetalle(servicio: MaquinasFalso, roles = ['encargado_mantenimiento']) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      { provide: MaquinasService, useValue: servicio },
      { provide: RepuestosService, useClass: RepuestosFalso },
      { provide: SessionService, useValue: { roles: signal(roles) } },
      { provide: ActivatedRoute, useValue: { snapshot: { paramMap: { get: () => '7' } } } },
    ],
  });
  const fixture = TestBed.createComponent(MaquinaDetallePage);
  await fixture.whenStable();
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const refrescar = async () => {
    await fixture.whenStable();
    fixture.detectChanges();
  };
  const seccion = () => el.querySelector('#repuestos-tipo-titulo')!.closest('section')! as HTMLElement;
  const boton = (texto: string) =>
    Array.from(seccion().querySelectorAll('button')).find((b) => b.textContent?.includes(texto));
  const tocar = async (texto: string) => {
    boton(texto)!.click();
    await refrescar();
  };
  const escribir = async (id: string, valor: string) => {
    const campo = seccion().querySelector<HTMLInputElement>(`#${id}`)!;
    campo.value = valor;
    campo.dispatchEvent(new Event('input'));
    await refrescar();
  };
  const elegir = async (valor: string) => {
    const select = seccion().querySelector<HTMLSelectElement>('#repuesto-nuevo')!;
    select.value = valor;
    select.dispatchEvent(new Event('change'));
    await refrescar();
  };
  return { fixture, el, seccion, boton, tocar, escribir, elegir, refrescar };
}

describe('MaquinaDetallePage · repuestos del tipo', () => {
  it('pide la lista del tipo de la máquina que se está viendo', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    const { seccion } = await montarDetalle(servicio);
    expect(servicio.consultas).toBe(1);
    expect(seccion().textContent).toContain('Repuestos del tipo de máquina');
  });

  it('el empleado y gerencia ven la lista como texto, sin editarla', async () => {
    for (const rol of ['empleado_mantenimiento', 'gerencia_administracion']) {
      const { seccion } = await montarDetalle(new MaquinasFalso([of([entrada(1, 2), entrada(3, 5)])]), [rol]);
      const texto = seccion().textContent ?? '';
      expect(texto, rol).toContain('R-001 · Repuesto 1');
      expect(texto, rol).toContain('mínimo: 5');
      expect(seccion().querySelector('button, input, select'), rol).toBeNull();
      TestBed.resetTestingModule();
    }
  });

  it('avisa cuando el tipo no tiene repuestos', async () => {
    const { seccion } = await montarDetalle(new MaquinasFalso([of([])]), ['empleado_mantenimiento']);
    expect(seccion().textContent).toContain('Este tipo todavía no tiene repuestos asociados.');
  });

  it('el encargado edita la lista y la guarda para el tipo de la máquina', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    const { tocar, elegir, escribir, seccion } = await montarDetalle(servicio);
    await elegir('3');
    await escribir('cantidad-nueva', '4');
    await tocar('Agregar repuesto');
    await tocar('Guardar lista');

    expect(servicio.reemplazos).toEqual([
      { tipoId: 5, items: [{ repuesto_id: 1, cantidad_minima: 2 }, { repuesto_id: 3, cantidad_minima: 4 }] },
    ]);
    expect(seccion().textContent).toContain('Lista de repuestos guardada.');
  });

  it('guardar queda deshabilitado mientras no haya cambios y se habilita al editar', async () => {
    const { boton, escribir } = await montarDetalle(new MaquinasFalso([of([entrada(1, 2)])]));
    expect(boton('Guardar lista')!.disabled).toBe(true);
    await escribir('minima-1', '7');
    expect(boton('Guardar lista')!.disabled).toBe(false);
  });

  it('descartar vuelve a la lista guardada sin guardar nada', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    const { tocar, escribir, seccion, boton } = await montarDetalle(servicio);
    await escribir('minima-1', '9');
    await tocar('Descartar cambios');
    expect(servicio.reemplazos).toEqual([]);
    expect(seccion().querySelector<HTMLInputElement>('#minima-1')!.value).toBe('2');
    expect(boton('Guardar lista')!.disabled).toBe(true);
  });

  it('si el backend rechaza, muestra su mensaje y conserva lo editado para reintentar', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    servicio.respuestaReemplazo = throwError(
      () => new HttpErrorResponse({ status: 404, error: { codigo: 'repuesto_inexistente', mensaje: 'Repuesto inexistente.' } }),
    );
    const { tocar, escribir, seccion, boton } = await montarDetalle(servicio);
    await escribir('minima-1', '9');
    await tocar('Guardar lista');

    expect(seccion().querySelector('[role="alert"]')?.textContent).toContain('Repuesto inexistente.');
    expect(seccion().querySelector<HTMLInputElement>('#minima-1')!.value).toBe('9');
    expect(boton('Guardar lista')!.disabled).toBe(false);
  });

  it('ante un error sin mensaje usa el texto genérico', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    servicio.respuestaReemplazo = throwError(() => new Error('caído'));
    const { tocar, escribir, seccion } = await montarDetalle(servicio);
    await escribir('minima-1', '9');
    await tocar('Guardar lista');
    expect(seccion().textContent).toContain('No se pudo guardar la lista. No se cambió nada.');
  });

  it('no guarda dos veces mientras espera la respuesta', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    servicio.respuestaReemplazo = new Subject<RepuestoDeTipoDto[]>().asObservable();
    const { fixture, tocar, escribir } = await montarDetalle(servicio);
    await escribir('minima-1', '9');
    await tocar('Guardar lista');
    (fixture.componentInstance as unknown as { guardarLista(): void }).guardarLista();
    expect(servicio.reemplazos).toHaveLength(1);
  });

  it('si la lista no carga lo avisa, los datos de la máquina se siguen viendo y se puede reintentar', async () => {
    const servicio = new MaquinasFalso([throwError(() => new Error('caído')), of([entrada(1, 2)])]);
    const { el, seccion, tocar } = await montarDetalle(servicio);
    expect(seccion().querySelector('[role="alert"]')?.textContent).toContain('No se pudieron cargar los repuestos del tipo.');
    expect(el.textContent).toContain('MAQ-1');

    await tocar('Reintentar');
    expect(servicio.consultas).toBe(2);
    expect(seccion().textContent).toContain('R-001 · Repuesto 1');
  });
});

describe('MaquinasPage · alta de tipo con lista de repuestos', () => {
  async function montar(servicio: MaquinasFalso, roles = ['encargado_mantenimiento']) {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        { provide: MaquinasService, useValue: servicio },
        { provide: RepuestosService, useClass: RepuestosFalso },
        { provide: SessionService, useValue: { roles: signal(roles) } },
      ],
    });
    const fixture = TestBed.createComponent(MaquinasPage);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const refrescar = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    return { fixture, el, refrescar };
  }

  it('crea el tipo con los repuestos agregados y después deja la lista vacía', async () => {
    const servicio = new MaquinasFalso([]);
    const { el, refrescar } = await montar(servicio);

    const nombre = el.querySelector<HTMLInputElement>('input[name="tipo"]')!;
    nombre.value = '  Torno ';
    nombre.dispatchEvent(new Event('input'));
    await refrescar();
    const select = el.querySelector<HTMLSelectElement>('#repuesto-nuevo')!;
    select.value = '2';
    select.dispatchEvent(new Event('change'));
    await refrescar();
    const cantidad = el.querySelector<HTMLInputElement>('#cantidad-nueva')!;
    cantidad.value = '3';
    cantidad.dispatchEvent(new Event('input'));
    await refrescar();
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes('Agregar repuesto'))!.click();
    await refrescar();
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes('Crear tipo'))!.click();
    await refrescar();

    expect(servicio.tiposCreados).toEqual([{ nombre: 'Torno', repuestos: [{ repuesto_id: 2, cantidad_minima: 3 }] }]);
    expect(el.querySelector('#minima-2')).toBeNull();
  });

  it('un tipo sin repuestos se crea con lista vacía', async () => {
    const servicio = new MaquinasFalso([]);
    const { el, refrescar } = await montar(servicio);
    const nombre = el.querySelector<HTMLInputElement>('input[name="tipo"]')!;
    nombre.value = 'Torno';
    nombre.dispatchEvent(new Event('input'));
    await refrescar();
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes('Crear tipo'))!.click();
    await refrescar();
    expect(servicio.tiposCreados).toEqual([{ nombre: 'Torno', repuestos: [] }]);
  });

  it('al elegir el tipo de la máquina nueva muestra su lista y, si se edita, la guarda al crear la máquina', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    const creadas: unknown[] = [];
    servicio.crear = ((datos: unknown) => {
      creadas.push(datos);
      return of(MAQUINA);
    }) as never;
    const { el, refrescar } = await montar(servicio);
    const poner = async (selector: string, valor: string, evento = 'input') => {
      const campo = el.querySelector<HTMLInputElement | HTMLSelectElement>(selector)!;
      campo.value = valor;
      campo.dispatchEvent(new Event(evento));
      await refrescar();
    };
    const opcion = Array.from(el.querySelectorAll<HTMLOptionElement>('select[name="tipoId"] option')).find((o) => o.textContent?.includes('Prensa'))!;
    await poner('select[name="tipoId"]', opcion.value, 'change');
    expect(servicio.tiposConsultados).toEqual([5]);
    expect(el.querySelector<HTMLInputElement>('#minima-1')!.value).toBe('2');

    await poner('input[name="codigo"]', 'MAQ-9');
    await poner('#minima-1', '8');
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes('Crear máquina'))!.click();
    await refrescar();

    expect(creadas).toHaveLength(1);
    expect(servicio.reemplazos).toEqual([{ tipoId: 5, items: [{ repuesto_id: 1, cantidad_minima: 8 }] }]);
  });

  it('si no se tocó la lista, crear la máquina no vuelve a guardarla', async () => {
    const servicio = new MaquinasFalso([of([entrada(1, 2)])]);
    servicio.crear = (() => of(MAQUINA)) as never;
    const { el, refrescar } = await montar(servicio);
    const select = el.querySelector<HTMLSelectElement>('select[name="tipoId"]')!;
    select.value = Array.from(select.options).find((o) => o.textContent?.includes('Prensa'))!.value;
    select.dispatchEvent(new Event('change'));
    await refrescar();
    const codigo = el.querySelector<HTMLInputElement>('input[name="codigo"]')!;
    codigo.value = 'MAQ-9';
    codigo.dispatchEvent(new Event('input'));
    await refrescar();
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes('Crear máquina'))!.click();
    await refrescar();
    expect(servicio.reemplazos).toEqual([]);
  });

  it('quien no es encargado no ve el formulario de alta', async () => {
    const { el } = await montar(new MaquinasFalso([]), ['empleado_mantenimiento']);
    expect(el.querySelector('#repuesto-nuevo')).toBeNull();
    expect(el.textContent).not.toContain('Crear tipo');
  });
});

describe('MaquinasHttpService · repuestos del tipo', () => {
  function configurar() {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    return { http: TestBed.inject(HttpTestingController), servicio: TestBed.inject(MaquinasHttpService) };
  }
  const URL = `${environment.apiUrl}/api/v0/tipos-maquina`;

  it('lee la lista con GET /tipos-maquina/{id}/repuestos', () => {
    const { http, servicio } = configurar();
    let recibido: RepuestoDeTipoDto[] = [];
    servicio.listarRepuestosDeTipo(5).subscribe((l) => (recibido = l));
    const peticion = http.expectOne(`${URL}/5/repuestos`);
    expect(peticion.request.method).toBe('GET');
    peticion.flush({ items: [entrada(1, 2)], total: 1, offset: 0, limit: 1 });
    expect(recibido).toEqual([entrada(1, 2)]);
    http.verify();
  });

  it('reemplaza la lista con PUT y el cuerpo {items}', () => {
    const { http, servicio } = configurar();
    const items = [{ repuesto_id: 1, cantidad_minima: 2 }];
    servicio.reemplazarRepuestosDeTipo(5, items).subscribe();
    const peticion = http.expectOne(`${URL}/5/repuestos`);
    expect(peticion.request.method).toBe('PUT');
    expect(peticion.request.body).toEqual({ items });
    peticion.flush({ items: [entrada(1, 2)], total: 1, offset: 0, limit: 1 });
    http.verify();
  });

  it('crea el tipo enviando también su lista de repuestos', () => {
    const { http, servicio } = configurar();
    servicio.crearTipo('Torno', [{ repuesto_id: 2, cantidad_minima: 3 }]).subscribe();
    const peticion = http.expectOne(URL);
    expect(peticion.request.method).toBe('POST');
    expect(peticion.request.body).toEqual({ nombre: 'Torno', repuestos: [{ repuesto_id: 2, cantidad_minima: 3 }] });
    peticion.flush({ id: 6, nombre: 'Torno', activo: true });
    http.verify();
  });

  it('crear un tipo sin lista envía repuestos vacío', () => {
    const { http, servicio } = configurar();
    servicio.crearTipo('Torno').subscribe();
    expect(http.expectOne(URL).request.body).toEqual({ nombre: 'Torno', repuestos: [] });
  });
});

describe('MockMaquinasService · repuestos del tipo', () => {
  it('en demostración arma la lista con los repuestos compatibles con ese tipo y no deja editarla', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const http = TestBed.inject(HttpTestingController);
    const mock = TestBed.inject(MockMaquinasService);
    let recibido: RepuestoDeTipoDto[] = [];
    mock.listarRepuestosDeTipo(5).subscribe((l) => (recibido = l));
    http.expectOne('mock/maquinas.json').flush({ items: [MAQUINA] });
    http.expectOne('mock/repuestos.json').flush({
      items: [
        { id: 1, codigo: 'R-001', nombre: 'A', maquinas_compatibles: [{ id: 7, codigo: 'MAQ-1', tipo_maquina: { nombre: 'Prensa' } }] },
        { id: 2, codigo: 'R-002', nombre: 'B', maquinas_compatibles: [{ id: 9, codigo: 'OTRA', tipo_maquina: { nombre: 'Torno' } }] },
        { id: 3, codigo: 'R-003', nombre: 'C' },
      ],
    });
    expect(recibido.map((i) => i.repuesto.id)).toEqual([1]);

    let error: unknown;
    mock.reemplazarRepuestosDeTipo(5, []).subscribe({ error: (e) => (error = e) });
    expect(error).toBeInstanceOf(Error);
  });
});
