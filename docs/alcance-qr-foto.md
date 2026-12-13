# Alcance de QR y reconocimiento por foto

Estado real de estas dos funciones, para el manual de usuario y la defensa (EC-05).

## Lectura de QR

| Pantalla | Qué hace el botón "Escanear" | Estado |
|---|---|---|
| Registrar uso de repuesto | **Simulado.** No abre la cámara: completa el código con uno de tres repuestos de demostración (`REP-00031`, `REP-00106`, `REP-00203`), elegido al azar. | Simulado |
| Reportar incidencia | **Simulado.** Igual: completa el código de máquina con uno de demostración. | Simulado |
| Alta y edición de repuesto | Intenta leer con la cámara del navegador (`BarcodeDetector`). Solo funciona en navegadores compatibles (por ejemplo Chrome o Edge) y con HTTPS o `localhost`. Si no se puede, avisa y se escribe el código a mano. | Parcial, sin prueba reproducible |

En todas las pantallas el código se puede **escribir a mano**, y ese camino es el que está probado de punta a punta (interfaz → API → base de datos).

**Pendiente:** lectura real de QR con la cámara en registrar uso y en reportar incidencia. Necesita HTTPS en el despliegue y pruebas con dispositivos reales.

## Reconocimiento de repuestos por foto

**No implementado (pendiente).** El sistema no identifica repuestos ni máquinas a partir de una imagen.

Lo que sí existe es la **adjunción de fotos a una incidencia**: se suben al reportarla y se ven en el detalle. Son archivos adjuntos; no se analizan.

## Fuera de alcance de esta entrega

- Lectura real de QR con cámara en registrar uso y reportar incidencia.
- Reconocimiento por foto.
