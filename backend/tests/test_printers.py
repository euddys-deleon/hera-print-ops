import json

import httpx

from app.db import SessionLocal
from app.models import Printer, Role

DETAIL_PRINTING = {
    "status": "printing", "printFileName": "soporte.gcode", "printProgress": 0.42, "printLayer": 84,
    "targetPrintLayer": 200, "printDuration": 1800, "estimatedTime": 2460.0, "rightTemp": 219.6,
    "rightTargetTemp": 220, "platTemp": 59.8, "platTargetTemp": 60, "chamberTemp": 31,
    "estimatedRightWeight": 35.5, "cameraStreamUrl": "http://192.168.1.50:8080/?action=stream",
    "firmwareVersion": "3.2.7", "errorCode": "",
}

AD5M_PRO = {
    "name": "AD5M Pro #1", "manufacturer": "Flashforge", "model": "Adventurer 5M Pro", "kind": "fdm",
    "connector": "flashforge_http", "ip_address": "192.168.1.50", "build_x_mm": 220, "build_y_mm": 220,
    "build_z_mm": 220, "has_camera": True, "compatible_materials": ["PLA", "PETG"],
    "credentials": {"serial_number": "SNADVA5MXXXXX", "check_code": "3f9a0c1e"},
}


def _transport(handler):
    return httpx.MockTransport(handler)


def test_alta_no_devuelve_credenciales_y_declara_capacidades(client, login):
    h = login(Role.production_manager)
    r = client.post("/api/printers", headers=h, json=AD5M_PRO)
    assert r.status_code == 201, r.text
    p = r.json()
    assert "3f9a0c1e" not in json.dumps(p)
    assert p["has_credentials"] is True
    assert p["port"] == 8898
    assert p["display_state"] == "unverified"  # nunca "disponible" sin probar
    caps = {c["capability"]: c["state"] for c in p["capabilities"]}
    assert caps["camera_stream"] == "declared"
    assert set(caps.values()) == {"declared"}
    with SessionLocal() as db:
        stored = db.get(Printer, p["id"]).credentials_encrypted
        assert b"3f9a0c1e" not in stored
    assert client.post("/api/printers", headers=h, json=AD5M_PRO).status_code == 409


def test_ip_publica_rechazada(client, login):
    h = login(Role.admin)
    r = client.post("/api/printers", headers=h, json=AD5M_PRO | {"ip_address": "8.8.8.8"})
    assert r.status_code == 422


def test_operador_no_registra_impresoras(client, login):
    h = login(Role.operator)
    assert client.post("/api/printers", headers=h, json=AD5M_PRO).status_code == 403


def test_prueba_de_conexion_real_verifica_lectura(app, client, login):
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"code": 0, "message": "Success", "detail": DETAIL_PRINTING})

    app.state.printer_transport = _transport(handler)
    h = login(Role.operator)
    hp = login(Role.admin)
    pid = client.post("/api/printers", headers=hp, json=AD5M_PRO).json()["id"]
    r = client.post(f"/api/printers/{pid}/test-connection", headers=h)
    assert r.status_code == 200
    out = r.json()
    assert out["ok"] is True
    assert seen["url"] == "http://192.168.1.50:8898/detail"
    assert seen["body"] == {"serialNumber": "SNADVA5MXXXXX", "checkCode": "3f9a0c1e"}
    snap = out["snapshot"]
    assert snap["state"] == "printing" and snap["progress"] == 0.42 and snap["remaining_s"] == 2460
    p = client.get(f"/api/printers/{pid}", headers=h).json()
    assert p["display_state"] == "printing"
    assert p["firmware_version"] == "3.2.7"
    caps = {c["capability"]: c["state"] for c in p["capabilities"]}
    assert caps["status_read"] == "verified" and caps["temperature_read"] == "verified"
    assert caps["start_print"] == "declared"  # nada de control se da por bueno sin probarlo

    # Cambiar la IP invalida lo verificado.
    p = client.patch(f"/api/printers/{pid}", headers=hp, json={"ip_address": "192.168.1.51"}).json()
    assert p["connection_status"] == "unknown"
    assert {c["state"] for c in p["capabilities"]} == {"declared"}


def test_errores_de_conexion(app, client, login):
    h = login(Role.admin)
    pid = client.post("/api/printers", headers=h, json=AD5M_PRO).json()["id"]
    cases = [
        (lambda r: httpx.Response(200, json={"code": 1, "message": "Access code is different"}), "auth_error"),
        (lambda r: httpx.Response(200, json={"code": -2, "message": "Lan mode error"}), "lan_mode_required"),
    ]
    for handler, expected in cases:
        app.state.printer_transport = _transport(handler)
        out = client.post(f"/api/printers/{pid}/test-connection", headers=h).json()
        assert out["ok"] is False and out["connection_status"] == expected

    def offline(request):
        raise httpx.ConnectError("sin ruta", request=request)

    app.state.printer_transport = _transport(offline)
    out = client.post(f"/api/printers/{pid}/test-connection", headers=h).json()
    assert out["connection_status"] == "offline"
    p = client.get(f"/api/printers/{pid}", headers=h).json()
    assert p["display_state"] == "offline"
    assert {c["capability"]: c["state"] for c in p["capabilities"]}["status_read"] == "failed"


def test_impresora_manual_laser(client, login):
    h = login(Role.admin)
    r = client.post("/api/printers", headers=h, json={
        "name": "Láser", "manufacturer": "Por definir", "model": "Por definir", "kind": "laser",
        "connector": "manual", "specs": {"tipo_laser": "por definir"}})
    assert r.status_code == 201
    p = r.json()
    assert p["capabilities"] == [] and p["display_state"] == "manual"
    assert p["connection_status"] == "not_applicable"
    assert client.post(f"/api/printers/{p['id']}/test-connection", headers=h).status_code == 400


def test_canales_multicolor_y_compatibilidad(client, login, pla):
    h = login(Role.admin)
    p = client.post("/api/printers", headers=h, json=AD5M_PRO | {
        "name": "Multicolor", "model": "AD5X", "color_channels": 4, "has_camera": False,
        "compatible_materials": ["PLA"]}).json()
    assert [c["index"] for c in p["channels"]] == [1, 2, 3, 4]
    assert "multi_material" in {c["capability"] for c in p["capabilities"]}
    spool = client.post("/api/spools", headers=h, json={
        "brand": "M", "material_type_id": pla, "color_name": "Rojo", "initial_net_weight_g": 1000,
        "purchase_price": 1200}).json()
    r = client.put(f"/api/printers/{p['id']}/channels/2", headers=h, json={"spool_id": spool["id"]})
    assert r.status_code == 200
    assert r.json()["channels"][1]["spool_id"] == spool["id"]
    # La misma bobina no puede estar en dos canales.
    assert client.put(f"/api/printers/{p['id']}/channels/3", headers=h,
                      json={"spool_id": spool["id"]}).status_code == 409
    # No se reducen canales con bobina asignada.
    assert client.patch(f"/api/printers/{p['id']}", headers=h, json={"color_channels": 1}).status_code == 409


def test_desactivar_conserva_historial(client, login):
    h = login(Role.admin)
    pid = client.post("/api/printers", headers=h, json=AD5M_PRO).json()["id"]
    r = client.delete(f"/api/printers/{pid}", headers=h)
    assert r.json()["display_state"] == "inactive"
    assert client.get("/api/printers", headers=h).json() == []
    assert len(client.get("/api/printers?include_inactive=true", headers=h).json()) == 1
    acts = [a["action"] for a in client.get("/api/audit?entity_type=printer", headers=h).json()]
    assert acts == ["printer.deactivate", "printer.create"]
