import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { SessionService } from '../../core/auth/session.service';
import { HlmBadgeImports } from '@shared/ui/badge';
import { HlmButtonImports } from '@shared/ui/button';
import { HlmCardImports } from '@shared/ui/card';
import { environment } from '../../../environments/environment';
import { RepuestoDto } from '../repuestos/repuestos.models';
import { RepuestosService } from '../repuestos/repuestos.service';
import { ListaRepuestosTipoComponent } from './lista-repuestos-tipo.component';
import { ESTADOS_MAQUINA, MAQUINAS_CONFIG } from './maquinas.config';
import {
  MaquinaDto,
  RepuestoDeTipoCreateDto,
  RepuestoDeTipoDto,
  TipoMaquinaDto,
} from './maquinas.models';
import { MaquinasService } from './maquinas.service';

type Carga = 'cargando' | 'listo' | 'error';

@Component({
  selector: 'app-maquina-detalle-page',
  standalone: true,
  imports: [
    RouterLink,
    FormsModule,
    HlmBadgeImports,
    HlmButtonImports,
    HlmCardImports,
    ListaRepuestosTipoComponent,
  ],
  templateUrl: './maquina-detalle.page.html',
})
export class MaquinaDetallePage {
  private readonly servicio = inject(MaquinasService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly ruta = inject(ActivatedRoute);
  private readonly sesion = inject(SessionService);
  private readonly repuestos = inject(RepuestosService);

  protected readonly config = MAQUINAS_CONFIG;
  protected readonly esDemo = environment.useMockData;
  protected readonly maquina = signal<MaquinaDto | null>(null);
  protected readonly carga = signal<Carga>('cargando');
  protected readonly guardando = signal(false);
  protected readonly mensajeEdicion = signal('');
  protected readonly tipos = signal<TipoMaquinaDto[]>([]);

  /** Lista de repuestos del tipo, tal como está guardada. */
  protected readonly listaGuardada = signal<RepuestoDeTipoDto[]>([]);
  protected readonly cargaLista = signal<Carga>('cargando');
  /** Lo que se está editando; solo la usa quien puede modificar la lista. */
  protected readonly borrador = signal<RepuestoDeTipoCreateDto[]>([]);
  protected readonly catalogo = signal<RepuestoDto[]>([]);
  protected readonly guardandoLista = signal(false);
  protected readonly mensajeLista = signal('');
  protected readonly errorLista = signal('');
  protected readonly listaModificada = computed(() => {
    const guardada = this.listaGuardada().map((i) => `${i.repuesto.id}:${i.cantidad_minima}`).sort();
    const editada = this.borrador().map((i) => `${i.repuesto_id}:${i.cantidad_minima}`).sort();
    return guardada.join('|') !== editada.join('|');
  });
  protected codigoEdicion = '';
  protected serieEdicion = '';
  protected estadoEdicion = '';
  protected tipoEdicion = 0;
  protected fechaEdicion = '';

  protected get puedeEditar(): boolean {
    return !this.esDemo && this.sesion.roles().includes('encargado_mantenimiento');
  }

  constructor() {
    this.cargar();
    if (this.puedeEditar) {
      this.servicio.listarTipos().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (tipos) => this.tipos.set(tipos),
        error: () => this.mensajeEdicion.set('No se pudieron cargar los tipos.'),
      });
      this.repuestos.listar().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (repuestos) => this.catalogo.set(repuestos),
        error: () => this.errorLista.set('No se pudieron cargar los repuestos para elegir.'),
      });
    }
  }

  protected cargar(): void {
    const id = Number(this.ruta.snapshot.paramMap.get('id'));
    this.carga.set('cargando');
    this.servicio
      .obtenerPorId(id)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (maquina) => {
          this.maquina.set(maquina);
          this.codigoEdicion = maquina.codigo;
          this.serieEdicion = maquina.numero_serie ?? '';
          this.estadoEdicion = maquina.estado;
          this.tipoEdicion = maquina.tipo_maquina_id;
          if (maquina.fecha_instalacion) {
            const fecha = new Date(maquina.fecha_instalacion);
            this.fechaEdicion = new Date(fecha.getTime() - fecha.getTimezoneOffset() * 60_000)
              .toISOString().slice(0, 16);
          } else {
            this.fechaEdicion = '';
          }
          this.carga.set('listo');
          this.cargarLista(maquina.tipo_maquina_id);
        },
        error: () => this.carga.set('error'),
      });
  }

  /** La lista falla por separado: si no carga, los datos de la máquina se siguen viendo. */
  protected cargarLista(tipoId: number | undefined = this.maquina()?.tipo_maquina_id): void {
    if (tipoId === undefined) return;
    this.cargaLista.set('cargando');
    this.servicio.listarRepuestosDeTipo(tipoId).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (lista) => {
        this.listaGuardada.set(lista);
        this.borrador.set(this.comoDatos(lista));
        this.cargaLista.set('listo');
      },
      error: () => this.cargaLista.set('error'),
    });
  }

  protected descartarLista(): void {
    this.borrador.set(this.comoDatos(this.listaGuardada()));
    this.errorLista.set('');
    this.mensajeLista.set('');
  }

  protected guardarLista(): void {
    const maquina = this.maquina();
    if (!maquina || this.guardandoLista()) return;
    this.guardandoLista.set(true);
    this.errorLista.set('');
    this.mensajeLista.set('');
    this.servicio.reemplazarRepuestosDeTipo(maquina.tipo_maquina_id, this.borrador()).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (lista) => {
        this.listaGuardada.set(lista);
        this.borrador.set(this.comoDatos(lista));
        this.mensajeLista.set(this.config.repuestosDelTipo.exito);
        this.guardandoLista.set(false);
      },
      error: (error: unknown) => {
        const detalle = error instanceof HttpErrorResponse ? (error.error as { mensaje?: string } | null)?.mensaje : null;
        this.errorLista.set(detalle ?? this.config.repuestosDelTipo.errorGuardar);
        this.guardandoLista.set(false);
      },
    });
  }

  private comoDatos(lista: RepuestoDeTipoDto[]): RepuestoDeTipoCreateDto[] {
    return lista.map((item) => ({ repuesto_id: item.repuesto.id, cantidad_minima: item.cantidad_minima }));
  }

  protected guardar(): void {
    const actual = this.maquina();
    if (!actual || !this.codigoEdicion.trim() || !this.estadoEdicion.trim() || this.guardando()) return;
    this.guardando.set(true);
    this.servicio.actualizar(actual.id, {
      codigo: this.codigoEdicion.trim(),
      numero_serie: this.serieEdicion.trim() || null,
      estado: this.estadoEdicion.trim(),
      tipo_maquina_id: Number(this.tipoEdicion),
      fecha_instalacion: this.fechaEdicion ? new Date(this.fechaEdicion).toISOString() : null,
    }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (maquina) => {
        this.maquina.set(maquina);
        this.mensajeEdicion.set('Máquina actualizada.');
        this.guardando.set(false);
      },
      error: () => {
        this.mensajeEdicion.set('No se pudo actualizar la máquina.');
        this.guardando.set(false);
      },
    });
  }

  protected estado(valor: string) {
    return ESTADOS_MAQUINA[valor] ?? { etiqueta: valor, variante: 'outline' as const };
  }

  protected fecha(valor: string | null | undefined): string {
    return valor ? new Date(valor).toLocaleString('es-AR') : this.config.detalle.noInformado;
  }
}
