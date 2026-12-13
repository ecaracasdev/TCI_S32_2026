import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router } from '@angular/router';
import {
  ROLES_CONSULTA_PEDIDOS,
  ROLES_CREACION_PEDIDOS,
  tieneAlgunRol,
} from '../../core/auth/roles.guard';
import { SessionService } from '../../core/auth/session.service';
import { HlmBadgeImports } from '@shared/ui/badge';
import { HlmButtonImports } from '@shared/ui/button';
import { HlmCardImports } from '@shared/ui/card';
import { SearchComponent, type SearchFunction } from '@shared/ui/search';
import { DataTableComponent } from '@shared/ui/table';
import { PedidoCompraCreateDto } from '../pedidos-compra/pedidos-compra.models';
import { PedidosCompraService } from '../pedidos-compra/pedidos-compra.service';
import { RepuestoDto, estadoDe } from '../repuestos/repuestos.models';
import { RepuestosService } from '../repuestos/repuestos.service';
import { COMPRAS_CONFIG } from './compras.config';

type Carga = 'cargando' | 'listo' | 'error';
type Vista = 'sin_stock' | 'bajo_minimo' | 'normal';
type Urgencia = 'normal' | 'urgente';

const CANTIDAD_MAXIMA = 9999;

/** Minúsculas y sin tildes, para que "valvula" encuentre "Válvula". */
const normalizar = (texto: string): string =>
  texto.toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g, '');

@Component({
  selector: 'app-compras-page',
  standalone: true,
  imports: [HlmBadgeImports, HlmButtonImports, HlmCardImports, SearchComponent, DataTableComponent],
  templateUrl: './compras.page.html',
})
export class ComprasPage {
  private readonly servicio = inject(RepuestosService);
  private readonly pedidos = inject(PedidosCompraService);
  private readonly router = inject(Router);
  private readonly sesion = inject(SessionService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly config = COMPRAS_CONFIG;

  protected readonly carga = signal<Carga>('cargando');
  protected readonly termino = signal('');
  protected readonly vista = signal<Vista>('sin_stock');
  protected readonly mostrarResumen = signal(false);
  /** Mientras se guarda el pedido: bloquea los botones para no crear dos veces. */
  protected readonly guardando = signal(false);
  /** Texto del error si el backend rechazó el pedido; null si no hubo error. */
  protected readonly errorGuardado = signal<string | null>(null);
  /** Aviso de éxito para quien no puede abrir el pedido creado (por ejemplo, el empleado). */
  protected readonly pedidoCreado = signal<number | null>(null);

  /** Gerencia es solo lectura: no ve el botón de generar. */
  protected readonly puedeCrear = computed(() => tieneAlgunRol(this.sesion.roles(), ROLES_CREACION_PEDIDOS));
  private readonly puedeVerPedidos = computed(() => tieneAlgunRol(this.sesion.roles(), ROLES_CONSULTA_PEDIDOS));
  protected readonly repuestos = signal<RepuestoDto[]>([]);

  /** Cantidad a pedir por repuesto (id -> cantidad). 0 marca un valor inválido escrito a mano. */
  protected readonly cantidades = signal<Record<number, number>>({});

  /**
   * Ids de los repuestos tildados. Es independiente de la pestaña, la búsqueda y la página:
   * cambiar de pestaña no deselecciona nada.
   */
  protected readonly seleccion = signal<ReadonlySet<number>>(new Set<number>());

  constructor() {
    this.cargar();
  }

  protected cargar(): void {
    this.carga.set('cargando');

    this.servicio
      .listar()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (items) => {
          const activos = items.filter((item) => item.activo);
          const cantidades: Record<number, number> = {};
          for (const item of activos) {
            cantidades[item.id] = this.cantidadSugerida(item);
          }

          this.cantidades.set(cantidades);
          // Como en el mockup, arrancan tildados los que ya llegaron al umbral. El usuario puede
          // destildarlos y no se crea nada hasta que confirme.
          this.seleccion.set(new Set(activos.filter((item) => estadoDe(item) !== 'normal').map((item) => item.id)));
          this.repuestos.set(activos);
          this.carga.set('listo');
        },
        error: () => {
          this.carga.set('error');
        },
      });
  }

  // ---------- Búsqueda y pestañas ----------

  protected readonly buscar: SearchFunction<RepuestoDto> = (_items, termino) => {
    this.termino.set(termino);
  };

  protected elegirVista(vista: Vista): void {
    this.vista.set(vista);
  }

  /** Repuestos que coinciden con la búsqueda (los contadores de las pestañas parten de acá). */
  private readonly buscados = computed(() => {
    const texto = normalizar(this.termino().trim());
    if (!texto) return this.repuestos();
    return this.repuestos().filter((r) => normalizar(`${r.nombre} ${r.codigo}`).includes(texto));
  });

  protected contar(vista: Vista): number {
    return this.buscados().filter((r) => estadoDe(r) === vista).length;
  }

  /** Lo que se muestra en pantalla: pestaña actual + búsqueda. */
  protected readonly visibles = computed(() => this.buscados().filter((r) => estadoDe(r) === this.vista()));

  // ---------- Selección ----------

  protected seleccionado(id: number): boolean {
    return this.seleccion().has(id);
  }

  protected alternar(id: number, marcado: boolean): void {
    this.seleccion.update((actual) => {
      const copia = new Set(actual);
      if (marcado) copia.add(id);
      else copia.delete(id);
      return copia;
    });
  }

  /** Casilla de la cabecera: marca o desmarca todo lo que se ve (pestaña actual + búsqueda). */
  protected readonly todosMarcados = computed(
    () => this.visibles().length > 0 && this.visibles().every((r) => this.seleccion().has(r.id)),
  );

  protected alternarTodos(marcado: boolean): void {
    this.seleccion.update((actual) => {
      const copia = new Set(actual);
      for (const r of this.visibles()) {
        if (marcado) copia.add(r.id);
        else copia.delete(r.id);
      }
      return copia;
    });
  }

  // ---------- Cantidades ----------

  /** Sugerencia provisoria: lo que falta para llegar al mínimo. TODO: confirmar con el equipo. */
  protected cantidadSugerida(r: RepuestoDto): number {
    return Math.max(1, r.stock_minimo - r.stock_disponible_total);
  }

  protected cantidad(id: number): number {
    return this.cantidades()[id] ?? 1;
  }

  protected cantidadValida(id: number): boolean {
    const cantidad = this.cantidad(id);
    return Number.isInteger(cantidad) && cantidad >= 1;
  }

  protected aumentar(id: number): void {
    this.ajustar(id, 1);
  }

  protected disminuir(id: number): void {
    this.ajustar(id, -1);
  }

  /** Para cuando la cantidad se escribe a mano en el campo. */
  protected cambiarCantidad(id: number, valor: string): void {
    const numero = Number(valor);
    const valida = valor.trim() !== '' && Number.isInteger(numero) && numero >= 1 && numero <= CANTIDAD_MAXIMA;
    this.cantidades.update((actual) => ({ ...actual, [id]: valida ? numero : 0 }));
  }

  private ajustar(id: number, delta: number): void {
    this.cantidades.update((actual) => ({
      ...actual,
      [id]: Math.min(CANTIDAD_MAXIMA, Math.max(1, (actual[id] || 1) + delta)),
    }));
  }

  // ---------- Etiquetas ----------

  protected motivo(r: RepuestoDto): string {
    const estado = estadoDe(r);
    if (estado === 'sin_stock') return 'Sin stock';
    if (estado === 'bajo_minimo') return 'Bajo mínimo';
    return 'Stock normal';
  }

  /** Columna "Motivo": por qué el repuesto está en la lista. */
  protected badgeMotivo(r: RepuestoDto) {
    const estado = estadoDe(r);
    if (estado === 'sin_stock') return { etiqueta: this.motivo(r), variante: 'destructive' as const };
    if (estado === 'bajo_minimo') return { etiqueta: this.motivo(r), variante: 'warning' as const };
    return { etiqueta: this.motivo(r), variante: 'success' as const };
  }

  /** Columna "Urgencia": solo existen normal y urgente (urgente cuando no hay stock). */
  protected badge(r: RepuestoDto) {
    return estadoDe(r) === 'sin_stock'
      ? { etiqueta: 'Urgente', variante: 'destructive' as const }
      : { etiqueta: 'Normal', variante: 'secondary' as const };
  }

  // ---------- Resumen del pedido ----------

  /** Los repuestos tildados, de todas las pestañas y páginas. */
  protected readonly seleccionados = computed(() => this.repuestos().filter((r) => this.seleccion().has(r.id)));

  protected readonly totalSeleccionados = computed(() => this.seleccionados().length);

  /** Líneas del pedido: lo que se muestra en la revisión y lo que se enviaría al backend. */
  protected readonly lineas = computed(() =>
    this.seleccionados().map((repuesto) => ({ repuesto, cantidad: this.cantidad(repuesto.id) })),
  );

  /** Valor para el contrato: PedidoCompraCreateDto.urgencia es 'normal' o 'urgente' (minúscula). */
  protected readonly urgencia = computed<Urgencia>(() =>
    this.seleccionados().some((r) => estadoDe(r) === 'sin_stock') ? 'urgente' : 'normal',
  );

  /** Texto para mostrar en pantalla. */
  protected readonly prioridadGeneral = computed(() => (this.urgencia() === 'urgente' ? 'Urgente' : 'Normal'));

  protected readonly hayCantidadInvalida = computed(() => this.seleccionados().some((r) => !this.cantidadValida(r.id)));

  protected readonly puedeRevisar = computed(() => this.totalSeleccionados() > 0 && !this.hayCantidadInvalida());

  protected abrirResumen(): void {
    if (this.puedeRevisar()) {
      this.errorGuardado.set(null);
      this.mostrarResumen.set(true);
    }
  }

  protected cerrarResumen(): void {
    if (this.guardando()) {
      return;
    }
    this.errorGuardado.set(null);
    this.mostrarResumen.set(false);
  }

  /** Cuerpo de POST /api/v0/pedidos-compra, armado con lo que se ve en el resumen. */
  private armarPedido(): PedidoCompraCreateDto {
    return {
      urgencia: this.urgencia(),
      motivo: this.config.motivoPedido,
      items: this.lineas().map((linea) => ({
        repuesto_id: linea.repuesto.id,
        cantidad_solicitada: linea.cantidad,
      })),
    };
  }

  /**
   * Guarda el pedido. Solo si el backend responde bien se limpia la selección y se abre el
   * pedido creado; si falla, el resumen queda abierto con el error y no se muestra éxito.
   */
  protected confirmar(): void {
    if (this.guardando() || !this.puedeRevisar()) {
      return;
    }

    this.guardando.set(true);
    this.errorGuardado.set(null);
    this.pedidoCreado.set(null);

    this.pedidos
      .crear(this.armarPedido())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (pedido) => {
          this.guardando.set(false);
          this.seleccion.set(new Set<number>());
          this.mostrarResumen.set(false);
          if (this.puedeVerPedidos()) {
            void this.router.navigate(['/pedidos-compra', pedido.id]);
          } else {
            // El empleado crea el pedido pero no tiene la pantalla de pedidos: se lo avisa acá.
            this.pedidoCreado.set(pedido.id);
          }
        },
        error: (error: unknown) => {
          this.guardando.set(false);
          this.errorGuardado.set(this.mensajeDe(error));
        },
      });
  }

  /** Usa el mensaje que manda el backend ({ mensaje }) y, si no hay, el texto genérico. */
  private mensajeDe(error: unknown): string {
    const detalle = error instanceof HttpErrorResponse ? (error.error as { mensaje?: unknown } | null) : null;
    const mensaje = typeof detalle?.mensaje === 'string' ? detalle.mensaje : null;
    return mensaje ? `${this.config.errorGuardar} ${mensaje}` : this.config.errorGuardar;
  }
}
