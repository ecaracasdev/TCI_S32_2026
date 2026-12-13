import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { HlmBadgeImports } from '@shared/ui/badge';
import { HlmButtonImports } from '@shared/ui/button';
import { HlmCardImports } from '@shared/ui/card';
import { DataTableComponent } from '@shared/ui/table';
import { ROLES_GESTION_RESERVAS, tieneAlgunRol } from '../../core/auth/roles.guard';
import { SessionService } from '../../core/auth/session.service';
import { ESTADOS_RESERVA, RESERVAS_CONFIG } from './reservas.config';
import { ReservaDto } from './reservas.models';
import { ReservasService } from './reservas.service';

type Carga = 'cargando' | 'listo' | 'error';

@Component({
  selector: 'app-reservas-page',
  standalone: true,
  imports: [RouterLink, HlmBadgeImports, HlmButtonImports, HlmCardImports, DataTableComponent],
  templateUrl: './reservas.page.html',
})
export class ReservasPage {
  private readonly servicio = inject(ReservasService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly sesion = inject(SessionService);

  protected readonly config = RESERVAS_CONFIG;
  protected readonly reservas = signal<ReservaDto[]>([]);
  protected readonly carga = signal<Carga>('cargando');
  protected readonly puedeCrear = computed(() => tieneAlgunRol(this.sesion.roles(), ROLES_GESTION_RESERVAS));

  constructor() {
    this.cargar();
  }

  protected cargar(): void {
    this.carga.set('cargando');
    this.servicio
      .listar()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (reservas) => {
          this.reservas.set(reservas);
          this.carga.set('listo');
        },
        error: () => this.carga.set('error'),
      });
  }

  protected estado(valor: ReservaDto['estado']) {
    return ESTADOS_RESERVA[valor];
  }

  protected fecha(valor: string): string {
    return new Date(valor).toLocaleString('es-AR');
  }
}
