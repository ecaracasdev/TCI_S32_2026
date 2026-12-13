import { ComponentFixture, TestBed } from '@angular/core/testing';
import { RepuestoDto } from '../repuestos/repuestos.models';
import { ListaRepuestosTipoComponent } from './lista-repuestos-tipo.component';
import { RepuestoDeTipoCreateDto } from './maquinas.models';

const repuesto = (id: number, activo = true) =>
  ({ id, codigo: `R-00${id}`, nombre: `Repuesto ${id}`, activo }) as unknown as RepuestoDto;

const CATALOGO = [repuesto(1), repuesto(2), repuesto(3), repuesto(4, false)];

async function montar(items: RepuestoDeTipoCreateDto[] = [], deshabilitado = false) {
  TestBed.configureTestingModule({});
  const fixture: ComponentFixture<ListaRepuestosTipoComponent> = TestBed.createComponent(ListaRepuestosTipoComponent);
  fixture.componentRef.setInput('catalogo', CATALOGO);
  fixture.componentRef.setInput('items', items);
  fixture.componentRef.setInput('deshabilitado', deshabilitado);
  const emitidos: RepuestoDeTipoCreateDto[][] = [];
  fixture.componentInstance.cambio.subscribe((lista) => emitidos.push(lista));
  await fixture.whenStable();
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;

  const refrescar = async () => {
    await fixture.whenStable();
    fixture.detectChanges();
  };
  const escribir = async (id: string, valor: string) => {
    const campo = el.querySelector<HTMLInputElement>(`#${id}`)!;
    campo.value = valor;
    campo.dispatchEvent(new Event('input'));
    await refrescar();
  };
  const elegir = async (valor: string) => {
    const select = el.querySelector<HTMLSelectElement>('#repuesto-nuevo')!;
    select.value = valor;
    select.dispatchEvent(new Event('change'));
    await refrescar();
  };
  const boton = (texto: string) =>
    Array.from(el.querySelectorAll('button')).find((b) => b.textContent?.includes(texto))!;
  const tocar = async (texto: string) => {
    boton(texto).click();
    await refrescar();
  };
  const opciones = () =>
    Array.from(el.querySelectorAll<HTMLOptionElement>('#repuesto-nuevo option')).map((o) => o.textContent?.trim() ?? '');
  const alerta = () => el.querySelector('[role="alert"]')?.textContent ?? '';
  return { fixture, el, emitidos, escribir, elegir, tocar, boton, opciones, alerta };
}

describe('ListaRepuestosTipoComponent', () => {
  it('muestra los repuestos de la lista con su cantidad mínima', async () => {
    const { el } = await montar([{ repuesto_id: 2, cantidad_minima: 4 }]);
    expect(el.textContent).toContain('R-002 · Repuesto 2');
    expect(el.querySelector<HTMLInputElement>('#minima-2')!.value).toBe('4');
  });

  it('avisa cuando la lista está vacía', async () => {
    const { el } = await montar([]);
    expect(el.textContent).toContain('Todavía no hay repuestos en la lista.');
  });

  it('ofrece solo repuestos activos que todavía no están en la lista', async () => {
    const { opciones } = await montar([{ repuesto_id: 1, cantidad_minima: 1 }]);
    const texto = opciones().join('|');
    expect(texto).toContain('R-002');
    expect(texto).toContain('R-003');
    expect(texto).not.toContain('R-001');
    expect(texto).not.toContain('R-004');
  });

  it('agrega el repuesto elegido con su cantidad y deja el formulario listo para otro', async () => {
    const { emitidos, elegir, escribir, tocar, el } = await montar([{ repuesto_id: 1, cantidad_minima: 2 }]);
    await elegir('3');
    await escribir('cantidad-nueva', '6');
    await tocar('Agregar repuesto');
    expect(emitidos).toEqual([[{ repuesto_id: 1, cantidad_minima: 2 }, { repuesto_id: 3, cantidad_minima: 6 }]]);
    expect(el.querySelector<HTMLSelectElement>('#repuesto-nuevo')!.value).toBe('');
    expect(el.querySelector<HTMLInputElement>('#cantidad-nueva')!.value).toBe('1');
  });

  it('no agrega si no se eligió repuesto', async () => {
    const { emitidos, tocar, alerta } = await montar([]);
    await tocar('Agregar repuesto');
    expect(emitidos).toEqual([]);
    expect(alerta()).toContain('Elegí un repuesto.');
  });

  it('no agrega con una cantidad menor a 1, decimal o vacía', async () => {
    const { emitidos, elegir, escribir, tocar, alerta } = await montar([]);
    await elegir('1');
    for (const valor of ['0', '-3', '1.5', '']) {
      await escribir('cantidad-nueva', valor);
      await tocar('Agregar repuesto');
    }
    expect(emitidos).toEqual([]);
    expect(alerta()).toContain('número entero de 1 o más');
  });

  it('quita un repuesto de la lista', async () => {
    const { emitidos, tocar } = await montar([
      { repuesto_id: 1, cantidad_minima: 1 },
      { repuesto_id: 2, cantidad_minima: 3 },
    ]);
    await tocar('Quitar');
    expect(emitidos).toEqual([[{ repuesto_id: 2, cantidad_minima: 3 }]]);
  });

  it('cambia la cantidad mínima de un repuesto sin tocar los demás', async () => {
    const { emitidos, escribir } = await montar([
      { repuesto_id: 1, cantidad_minima: 1 },
      { repuesto_id: 2, cantidad_minima: 3 },
    ]);
    await escribir('minima-2', '9');
    expect(emitidos).toEqual([[{ repuesto_id: 1, cantidad_minima: 1 }, { repuesto_id: 2, cantidad_minima: 9 }]]);
  });

  it('rechaza una cantidad mínima inválida al editar y no avisa ningún cambio', async () => {
    const { emitidos, escribir, alerta } = await montar([{ repuesto_id: 1, cantidad_minima: 2 }]);
    for (const valor of ['0', '2.5', '-1']) await escribir('minima-1', valor);
    expect(emitidos).toEqual([]);
    expect(alerta()).toContain('número entero de 1 o más');
  });

  it('deshabilitado no deja agregar, quitar ni editar', async () => {
    const { el } = await montar([{ repuesto_id: 1, cantidad_minima: 2 }], true);
    const controles = Array.from(el.querySelectorAll<HTMLButtonElement | HTMLInputElement | HTMLSelectElement>('button, input, select'));
    expect(controles.length).toBeGreaterThan(0);
    expect(controles.every((control) => control.disabled)).toBe(true);
  });

  it('cuando ya se agregaron todos los repuestos activos lo avisa y no ofrece más', async () => {
    const { opciones, el } = await montar([
      { repuesto_id: 1, cantidad_minima: 1 },
      { repuesto_id: 2, cantidad_minima: 1 },
      { repuesto_id: 3, cantidad_minima: 1 },
    ]);
    expect(opciones()).toEqual(['Ya agregaste todos los repuestos activos.']);
    expect(el.querySelector<HTMLSelectElement>('#repuesto-nuevo')!.disabled).toBe(true);
  });
});
