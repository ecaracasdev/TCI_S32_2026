"""EC-02 de punta a punta: el rechazo por rol no avisa y la liberación autorizada sí."""

from services.notificaciones import NotificadorFalso, obtener_notificador
from tests.test_reservas import entorno, existencias_libres, nueva, sesion  # noqa: F401


def test_liberar_como_empleado_da_403_sin_aviso_y_como_encargado_avisa(entorno):
    client, base = entorno
    espia = NotificadorFalso()
    client.app.dependency_overrides[obtener_notificador] = lambda: espia
    empleado = sesion(client, "empleado@demo.invalid")
    encargado = sesion(client, "encargado@demo.invalid")
    (repuesto, ubicacion, _), = existencias_libres(base, 3, 1)
    reserva = client.post("/api/v0/reservas", headers=empleado, json=nueva((repuesto, ubicacion, 1))).json()
    espia.enviados.clear()

    assert client.post(f"/api/v0/reservas/{reserva['id']}/liberacion", headers=empleado).status_code == 403
    assert espia.enviados == []

    assert client.post(f"/api/v0/reservas/{reserva['id']}/liberacion", headers=encargado).status_code == 200
    (aviso,) = [a for a in espia.enviados if a.evento == "reserva_liberada"]
    assert "encargado@demo.invalid" in aviso.destinatarios and "empleado@demo.invalid" in aviso.destinatarios
    assert "1 x" in aviso.impacto
