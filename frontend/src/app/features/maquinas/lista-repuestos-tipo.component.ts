import { Component, computed, input, output, signal } from '@angular/core';
import { HlmButtonImports } from '@shared/ui/button';
import { HlmInputImports } from '@shared/ui/input';
import { HlmLabelImports } from '@shared/ui/label';
import { RepuestoDto } from '../repuestos/repuestos.models';
import { MAQUINAS_CONFIG } from './maquinas.config';
import { RepuestoDeTipoCreateDto } from './maquinas.models';

/**
 * Editor de la lista de repuestos de un tipo de máquina: agrega, quita y cambia la cantidad
 * mínima. No guarda nada: avisa cada cambio con `cambio` y quien lo usa decide cuándo guardar.
 */
@Component({
  selector: 'app-lista-repuestos-tipo',
  standalone: true,
  imports: [HlmButtonImports, HlmInputImports, HlmLabelImports],
  template: `
    <div class="flex flex-col gap-4">
      @if (items().length === 0) {
        <p class="text-sm text-muted-foreground">{{ config.vacia }}</p>
      } @else {
        <ul class="flex flex-col gap-2">
          @for (item of items(); track item.repuesto_id) {
            <li class="flex flex-wrap items-end gap-3 rounded-lg border border-border p-3">
              <span class="min-w-48 flex-1 font-medium">{{ nombreDe(item.repuesto_id) }}</span>
              <div class="flex flex-col gap-1">
                <label hlmLabel [for]="'minima-' + item.repuesto_id">{{ config.cantidad }}</label>
                <input
                  hlmInput
                  type="number"
                  min="1"
                  class="w-28"
                  [id]="'minima-' + item.repuesto_id"
                  [disabled]="deshabilitado()"
                  [value]="item.cantidad_minima"
                  (input)="cambiarCantidad(item.repuesto_id, $any($event.target).value)"
                />
              </div>
              <button
                hlmBtn
                variant="outline"
                type="button"
                [disabled]="deshabilitado()"
                (click)="quitar(item.repuesto_id)"
              >
                {{ config.quitar }}
              </button>
            </li>
          }
        </ul>
      }

      <div class="flex flex-wrap items-end gap-3">
        <div class="flex min-w-48 flex-1 flex-col gap-1">
          <label hlmLabel for="repuesto-nuevo">{{ config.repuesto }}</label>
          <select
            hlmInput
            id="repuesto-nuevo"
            [disabled]="deshabilitado() || disponibles().length === 0"
            [value]="repuestoNuevo()"
            (change)="repuestoNuevo.set($any($event.target).value)"
          >
            <option value="">{{ disponibles().length === 0 ? config.sinMas : config.elegir }}</option>
            @for (repuesto of disponibles(); track repuesto.id) {
              <option [value]="repuesto.id" [selected]="'' + repuesto.id === repuestoNuevo()">
                {{ repuesto.codigo }} · {{ repuesto.nombre }}
              </option>
            }
          </select>
        </div>
        <div class="flex flex-col gap-1">
          <label hlmLabel for="cantidad-nueva">{{ config.cantidad }}</label>
          <input
            hlmInput
            id="cantidad-nueva"
            type="number"
            min="1"
            class="w-28"
            [disabled]="deshabilitado()"
            [value]="cantidadNueva()"
            (input)="cantidadNueva.set($any($event.target).value)"
          />
        </div>
        <button hlmBtn type="button" [disabled]="deshabilitado()" (click)="agregar()">
          {{ config.agregar }}
        </button>
      </div>

      @if (error()) {
        <p role="alert" class="text-sm text-destructive">{{ error() }}</p>
      }
    </div>
  `,
})
export class ListaRepuestosTipoComponent {
  /** Repuestos entre los que se puede elegir. */
  readonly catalogo = input.required<RepuestoDto[]>();
  /** Lista actual. */
  readonly items = input.required<RepuestoDeTipoCreateDto[]>();
  readonly deshabilitado = input(false);
  readonly cambio = output<RepuestoDeTipoCreateDto[]>();

  protected readonly config = MAQUINAS_CONFIG.editor;
  protected readonly repuestoNuevo = signal('');
  protected readonly cantidadNueva = signal('1');
  protected readonly error = signal('');

  /** Solo repuestos activos que todavía no están en la lista. */
  protected readonly disponibles = computed(() =>
    this.catalogo().filter(
      (repuesto) => repuesto.activo && !this.items().some((item) => item.repuesto_id === repuesto.id),
    ),
  );

  protected nombreDe(repuestoId: number): string {
    const repuesto = this.catalogo().find((item) => item.id === repuestoId);
    return repuesto ? `${repuesto.codigo} · ${repuesto.nombre}` : `Repuesto #${repuestoId}`;
  }

  protected agregar(): void {
    const repuestoId = Number(this.repuestoNuevo());
    if (!repuestoId) {
      this.error.set(this.config.elegirRepuesto);
      return;
    }
    const cantidad = Number(this.cantidadNueva());
    if (!Number.isInteger(cantidad) || cantidad < 1) {
      this.error.set(this.config.cantidadInvalida);
      return;
    }
    this.error.set('');
    this.repuestoNuevo.set('');
    this.cantidadNueva.set('1');
    this.cambio.emit([...this.items(), { repuesto_id: repuestoId, cantidad_minima: cantidad }]);
  }

  protected quitar(repuestoId: number): void {
    this.error.set('');
    this.cambio.emit(this.items().filter((item) => item.repuesto_id !== repuestoId));
  }

  protected cambiarCantidad(repuestoId: number, valor: string): void {
    const cantidad = Number(valor);
    if (!Number.isInteger(cantidad) || cantidad < 1) {
      this.error.set(this.config.cantidadInvalida);
      return;
    }
    this.error.set('');
    this.cambio.emit(
      this.items().map((item) => (item.repuesto_id === repuestoId ? { ...item, cantidad_minima: cantidad } : item)),
    );
  }
}
