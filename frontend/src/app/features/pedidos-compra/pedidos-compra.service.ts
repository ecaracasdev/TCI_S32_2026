import { Observable } from 'rxjs';
import {
  AprobarPedidoCompraDto,
  CancelarPedidoCompraDto,
  PedidoCompraCreateDto,
  PedidoCompraDto,
  RecepcionCompraCreateDto,
  RecepcionCompraDto,
  UbicacionDto,
} from './pedidos-compra.models';

export abstract class PedidosCompraService {
  abstract listar(): Observable<PedidoCompraDto[]>;
  abstract obtenerPorId(id: number): Observable<PedidoCompraDto>;
  /** Crea un pedido nuevo (queda en estado 'creado') y devuelve el pedido guardado, con su id. */
  abstract crear(datos: PedidoCompraCreateDto): Observable<PedidoCompraDto>;
  abstract listarUbicaciones(): Observable<UbicacionDto[]>;
  abstract aprobar(pedidoId: number, datos?: AprobarPedidoCompraDto): Observable<PedidoCompraDto>;
  abstract cancelar(pedidoId: number, datos: CancelarPedidoCompraDto): Observable<PedidoCompraDto>;
  abstract registrarRecepcion(
    pedidoId: number,
    datos: RecepcionCompraCreateDto,
  ): Observable<RecepcionCompraDto>;
}
