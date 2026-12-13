export const COMPRAS_CONFIG = {
  eyebrow: 'ABASTECIMIENTO · REPOSICIÓN',

  titulo: 'Lista de compras',

  descripcion:
    'Revisá los repuestos sugeridos para compra según disponibilidad y umbral.',

  cargando: 'Cargando repuestos...',

  error: 'No se pudieron cargar los repuestos.',

  vacio: 'No hay repuestos para mostrar.',

  buscar: 'Buscar',

  buscarPlaceholder:
    'Buscar por nombre o código',

  generar:
    'Generar orden de compra',

  filtros: {
    sinStock: 'Sin stock',
    bajoMinimo: 'Bajo mínimo',
    normal: 'Stock normal',
  },

  columnas: {
    repuesto: 'Repuesto',
    disponible: 'Disponible',
    minimo: 'Mínimo',
    cantidad: 'Cantidad sugerida',
    urgencia: 'Urgencia',
    motivo: 'Motivo',
  },

  resumen: {
    seleccionados: 'repuestos seleccionados',
    prioridad: 'Prioridad',
    eyebrow: 'ORDEN DE COMPRA',
    titulo: 'Revisión de orden de compra',
    descripcion: 'Revisá las líneas antes de confirmar. Al confirmar se guarda un pedido nuevo.',
    estadoInicial: 'Se guarda como Creado',
    guardando: 'Guardando...',
    confirmar: 'Confirmar orden',
    cancelar: 'Cancelar',
  },

  /** Motivo que se guarda en el pedido: sale de la lista de compras por faltante o bajo mínimo. */
  motivoPedido: 'Reposición desde la lista de compras (faltante o bajo mínimo).',

  errorGuardar: 'No se pudo crear el pedido. No se guardó nada.',

  /** Aviso para quien no puede abrir el pedido (el empleado). */
  pedidoCreado: (id: number) => `Pedido #${id} creado. Lo va a revisar el encargado de mantenimiento.`,

  urgencias: {
    urgente: 'Urgente',
    bajoMinimo: 'Bajo mínimo',
    normal: 'Normal',
  },
} as const;