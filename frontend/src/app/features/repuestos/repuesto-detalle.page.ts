import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { HlmBadgeImports } from '@shared/ui/badge';
import { HlmButtonImports } from '@shared/ui/button';
import { HlmCardImports } from '@shared/ui/card';
import { DataTableComponent } from '@shared/ui/table';
import { environment } from '../../../environments/environment';
import { ROLES_CONSULTA_PEDIDOS, tieneAlgunRol } from '../../core/auth/roles.guard';
import { SessionService } from '../../core/auth/session.service';
import { ESTADOS_STOCK, REPUESTOS_CONFIG, TIPOS_MOVIMIENTO } from './repuestos.config';
import { MovimientoStockDto, ROLES_ESCRITURA, RepuestoDto, estadoDe } from './repuestos.models';
import { RepuestosService } from './repuestos.service';

type Carga = 'cargando' | 'listo' | 'error';

@Component({
  selector: 'app-repuesto-detalle-page',
  standalone: true,
  imports: [RouterLink, HlmBadgeImports, HlmButtonImports, HlmCardImports, DataTableComponent],
  templateUrl: './repuesto-detalle.page.html',
})
export class RepuestoDetallePage {
  // Mock o real: lo decide la ruta (app.routes.ts) según environment.useMockData.
  private readonly servicio = inject(RepuestosService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly ruta = inject(ActivatedRoute);

  protected readonly config = REPUESTOS_CONFIG;
  protected readonly esDemo = environment.useMockData;
  private readonly sesion = inject(SessionService);
  protected readonly puedeEditar = computed(() =>
    this.sesion.roles().some((rol) => ROLES_ESCRITURA.includes(rol.toLowerCase())),
  );

  protected readonly puedeVerPedidos = computed(() =>
    tieneAlgunRol(this.sesion.roles(), ROLES_CONSULTA_PEDIDOS),
  );

  protected readonly repuesto = signal<RepuestoDto | null>(null);
  protected readonly carga = signal<Carga>('cargando');
  protected readonly historia = signal<MovimientoStockDto[]>([]);
  protected readonly cargaHistoria = signal<Carga>('cargando');

  constructor() {
    this.cargar();
  }

  protected cargar(): void {
    const id = Number(this.ruta.snapshot.paramMap.get('id'));
    if (!Number.isInteger(id) || id <= 0) {
      this.carga.set('error');
      return;
    }
    this.carga.set('cargando');
    this.servicio
      .obtener(id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (repuesto) => {
          this.repuesto.set(repuesto);
          this.carga.set('listo');
          this.cargarHistoria(repuesto.id);
        },
        error: () => this.carga.set('error'),
      });
  }

  /** La historia falla por separado: si no carga, el resto de la ficha se sigue viendo. */
  protected cargarHistoria(id: number | undefined = this.repuesto()?.id): void {
    if (id === undefined) return;
    this.cargaHistoria.set('cargando');
    this.servicio
      .listarMovimientos(id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (movimientos) => {
          this.historia.set(movimientos);
          this.cargaHistoria.set('listo');
        },
        error: () => this.cargaHistoria.set('error'),
      });
  }

  protected tipo(movimiento: MovimientoStockDto) {
    return TIPOS_MOVIMIENTO[movimiento.tipo_movimiento];
  }

  /** Lo que cambió en el stock físico; si solo cambió lo reservado, esa variación. */
  protected cantidad(movimiento: MovimientoStockDto): string {
    const fisica = movimiento.variacion_fisica;
    const variacion = fisica !== 0 ? fisica : movimiento.variacion_reservada;
    const texto = variacion > 0 ? `+${variacion}` : `${variacion}`;
    return fisica !== 0 ? texto : `${texto} ${this.config.historia.reservado}`;
  }

  protected fecha(valor: string): string {
    return new Date(valor).toLocaleString('es-AR');
  }

  protected info(repuesto: RepuestoDto) {
    return ESTADOS_STOCK[estadoDe(repuesto)];
  }
}
