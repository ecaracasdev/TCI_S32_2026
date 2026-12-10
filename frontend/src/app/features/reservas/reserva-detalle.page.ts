import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Observable } from 'rxjs';
import { HlmBadgeImports } from '@shared/ui/badge';
import { HlmButtonImports } from '@shared/ui/button';
import { HlmCardImports } from '@shared/ui/card';
import { HlmInputImports } from '@shared/ui/input';
import { HlmLabelImports } from '@shared/ui/label';
import { ROLES_GESTION_RESERVAS, ROLES_LIBERAR_RESERVA, tieneAlgunRol } from '../../core/auth/roles.guard';
import { SessionService } from '../../core/auth/session.service';
import { ToastService } from '../../core/services/toast.service';
import { ESTADOS_RESERVA, RESERVAS_CONFIG } from './reservas.config';
import { mensajeDe } from './reservas.errores';
import { ReservaDto } from './reservas.models';
import { ReservasService } from './reservas.service';

type Carga = 'cargando' | 'listo' | 'error';
type Panel = 'ejecutar' | 'liberar' | null;

@Component({
  selector: 'app-reserva-detalle-page',
  standalone: true,
  imports: [RouterLink, HlmBadgeImports, HlmButtonImports, HlmCardImports, HlmInputImports, HlmLabelImports],
  templateUrl: './reserva-detalle.page.html',
})
export class ReservaDetallePage {
  private readonly servicio = inject(ReservasService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly ruta = inject(ActivatedRoute);
  private readonly toast = inject(ToastService);
  private readonly sesion = inject(SessionService);

  protected readonly config = RESERVAS_CONFIG;
  protected readonly reserva = signal<ReservaDto | null>(null);
  protected readonly carga = signal<Carga>('cargando');

  protected readonly panel = signal<Panel>(null);
  /** Cantidad consumida por partida (id de partida -> cantidad). */
  protected readonly consumos = signal<Record<number, number>>({});
  protected readonly consumoInvalido = signal(false);
  protected readonly operando = signal(false);
  protected readonly errorAccion = signal<string | null>(null);

  protected readonly puedeEjecutar = computed(
    () => this.reserva()?.estado === 'activa' && tieneAlgunRol(this.sesion.roles(), ROLES_GESTION_RESERVAS),
  );
  protected readonly puedeLiberar = computed(
    () => this.reserva()?.estado === 'activa' && tieneAlgunRol(this.sesion.roles(), ROLES_LIBERAR_RESERVA),
  );

  constructor() {
    this.cargar();
  }

  protected cargar(): void {
    const id = Number(this.ruta.snapshot.paramMap.get('id'));
    this.carga.set('cargando');
    this.servicio
      .obtenerPorId(id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (reserva) => {
          this.reserva.set(reserva);
          this.carga.set('listo');
        },
        error: () => this.carga.set('error'),
      });
  }

  protected abrirPanel(panel: Exclude<Panel, null>): void {
    const reserva = this.reserva();
    if (!reserva) return;
    this.panel.set(panel);
    this.errorAccion.set(null);
    this.consumoInvalido.set(false);
    this.consumos.set(Object.fromEntries(reserva.items.map((item) => [item.id, item.cantidad])));
  }

  protected cerrarPanel(): void {
    if (this.operando()) return;
    this.panel.set(null);
    this.errorAccion.set(null);
    this.consumoInvalido.set(false);
  }

  protected cambiarConsumo(itemId: number, valor: string): void {
    this.consumos.update((actual) => ({ ...actual, [itemId]: Number(valor) }));
    this.consumoInvalido.set(false);
  }

  protected ejecutar(): void {
    const reserva = this.reserva();
    if (!reserva || this.operando()) return;

    const consumos = this.consumos();
    const validos = reserva.items.every((item) => {
      const cantidad = consumos[item.id] ?? 0;
      return Number.isInteger(cantidad) && cantidad >= 0 && cantidad <= item.cantidad;
    });
    const items = reserva.items
      .filter((item) => (consumos[item.id] ?? 0) > 0)
      .map((item) => ({ item_reserva_id: item.id, cantidad_consumida: consumos[item.id] }));
    if (!validos || items.length === 0) {
      this.consumoInvalido.set(true);
      return;
    }
    this.operar(this.servicio.ejecutar(reserva.id, { items }), this.config.acciones.exitoEjecutar);
  }

  protected liberar(): void {
    const reserva = this.reserva();
    if (!reserva || this.operando()) return;
    this.operar(this.servicio.liberar(reserva.id), this.config.acciones.exitoLiberar);
  }

  private operar(accion: Observable<ReservaDto>, exito: string): void {
    this.operando.set(true);
    this.errorAccion.set(null);
    accion.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (actualizada) => {
        this.reserva.set(actualizada);
        this.operando.set(false);
        this.panel.set(null);
        this.toast.show({ message: exito, variant: 'success' });
      },
      error: (error: unknown) => {
        this.operando.set(false);
        this.errorAccion.set(mensajeDe(error, this.config.acciones.error));
      },
    });
  }

  protected estado(valor: ReservaDto['estado']) {
    return ESTADOS_RESERVA[valor];
  }

  protected fecha(valor: string): string {
    return new Date(valor).toLocaleString('es-AR');
  }
}
