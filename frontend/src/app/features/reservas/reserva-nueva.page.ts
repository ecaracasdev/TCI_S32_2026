import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router, RouterLink } from '@angular/router';
import { HlmButtonImports } from '@shared/ui/button';
import { HlmCardImports } from '@shared/ui/card';
import { HlmInputImports } from '@shared/ui/input';
import { HlmLabelImports } from '@shared/ui/label';
import { ToastService } from '../../core/services/toast.service';
import { RepuestoDto, StockUbicacionDto } from '../repuestos/repuestos.models';
import { RepuestosService } from '../repuestos/repuestos.service';
import { RESERVAS_CONFIG } from './reservas.config';
import { mensajeDe } from './reservas.errores';
import { ReservasService } from './reservas.service';

type Carga = 'cargando' | 'listo' | 'error';

interface Partida {
  clave: number;
  repuestoId: number | null;
  ubicacionId: number | null;
  cantidad: number;
}

@Component({
  selector: 'app-reserva-nueva-page',
  standalone: true,
  imports: [RouterLink, HlmButtonImports, HlmCardImports, HlmInputImports, HlmLabelImports],
  templateUrl: './reserva-nueva.page.html',
})
export class ReservaNuevaPage {
  private readonly reservas = inject(ReservasService);
  private readonly repuestosService = inject(RepuestosService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  private readonly destroyRef = inject(DestroyRef);
  private siguienteClave = 1;

  protected readonly config = RESERVAS_CONFIG;
  protected readonly carga = signal<Carga>('cargando');
  protected readonly repuestos = signal<RepuestoDto[]>([]);

  protected readonly titulo = signal('');
  protected readonly motivo = signal('');
  protected readonly fecha = signal('');
  protected readonly partidas = signal<Partida[]>([this.partidaVacia()]);

  protected readonly guardando = signal(false);
  protected readonly errores = signal<string[]>([]);
  protected readonly errorGuardado = signal<string | null>(null);

  /** Solo se reserva stock de repuestos activos que tengan alguna ubicación con disponible. */
  protected readonly reservables = computed(() =>
    this.repuestos().filter(
      (repuesto) => repuesto.activo && (repuesto.stock ?? []).some((fila) => fila.cantidad_disponible > 0),
    ),
  );

  constructor() {
    this.cargar();
  }

  protected cargar(): void {
    this.carga.set('cargando');
    this.repuestosService
      .listar()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (repuestos) => {
          this.repuestos.set(repuestos);
          this.carga.set('listo');
        },
        error: () => this.carga.set('error'),
      });
  }

  protected ubicacionesDe(repuestoId: number | null): StockUbicacionDto[] {
    const repuesto = this.repuestos().find((item) => item.id === repuestoId);
    return (repuesto?.stock ?? []).filter((fila) => fila.cantidad_disponible > 0);
  }

  protected disponibleDe(partida: Partida): number {
    return (
      this.ubicacionesDe(partida.repuestoId).find((fila) => fila.ubicacion_id === partida.ubicacionId)
        ?.cantidad_disponible ?? 0
    );
  }

  protected agregarPartida(): void {
    this.partidas.update((lista) => [...lista, this.partidaVacia()]);
  }

  protected quitarPartida(clave: number): void {
    this.partidas.update((lista) => (lista.length > 1 ? lista.filter((p) => p.clave !== clave) : lista));
  }

  protected cambiarRepuesto(clave: number, valor: string): void {
    const repuestoId = valor ? Number(valor) : null;
    const unica = this.ubicacionesDe(repuestoId);
    this.actualizar(clave, {
      repuestoId,
      ubicacionId: unica.length === 1 ? unica[0].ubicacion_id : null,
      cantidad: 1,
    });
  }

  protected cambiarUbicacion(clave: number, valor: string): void {
    this.actualizar(clave, { ubicacionId: valor ? Number(valor) : null, cantidad: 1 });
  }

  protected cambiarCantidad(clave: number, valor: string): void {
    this.actualizar(clave, { cantidad: Number(valor) });
  }

  protected crear(): void {
    if (this.guardando()) return;
    const problemas = this.validar();
    this.errores.set(problemas);
    if (problemas.length > 0) return;

    this.guardando.set(true);
    this.errorGuardado.set(null);
    this.reservas
      .crear({
        titulo: this.titulo().trim(),
        motivo: this.motivo().trim() || null,
        planificada_para: new Date(this.fecha()).toISOString(),
        items: this.partidas().map((p) => ({
          repuesto_id: p.repuestoId as number,
          ubicacion_id: p.ubicacionId as number,
          cantidad: p.cantidad,
        })),
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (reserva) => {
          this.guardando.set(false);
          this.toast.show({ message: this.config.formulario.exito, variant: 'success' });
          void this.router.navigate(['/reservas', reserva.id]);
        },
        error: (error: unknown) => {
          this.guardando.set(false);
          this.errorGuardado.set(mensajeDe(error, this.config.formulario.errorCrear));
        },
      });
  }

  private validar(): string[] {
    const f = this.config.formulario;
    const problemas: string[] = [];
    if (!this.titulo().trim()) problemas.push(f.tituloObligatorio);
    if (!this.fecha() || Number.isNaN(new Date(this.fecha()).getTime())) problemas.push(f.fechaObligatoria);

    const partidas = this.partidas();
    const completas = partidas.every(
      (p) => p.repuestoId !== null && p.ubicacionId !== null && Number.isInteger(p.cantidad) && p.cantidad >= 1,
    );
    if (!completas) {
      problemas.push(f.partidasInvalidas);
    } else {
      const claves = partidas.map((p) => `${p.repuestoId}-${p.ubicacionId}`);
      if (new Set(claves).size !== claves.length) problemas.push(f.partidaRepetida);
      if (partidas.some((p) => p.cantidad > this.disponibleDe(p))) problemas.push(f.cantidadExcedida);
    }
    return problemas;
  }

  private actualizar(clave: number, cambios: Partial<Partida>): void {
    this.partidas.update((lista) => lista.map((p) => (p.clave === clave ? { ...p, ...cambios } : p)));
  }

  private partidaVacia(): Partida {
    return { clave: this.siguienteClave++, repuestoId: null, ubicacionId: null, cantidad: 1 };
  }
}
