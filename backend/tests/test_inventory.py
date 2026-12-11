import threading
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.db import SessionLocal, get_engine
from app.models import MovementKind, Role
from app.services import inventory as inv


def _spool(client, h, pla, **kw):
    body = {"brand": "Marca", "material_type_id": pla, "color_name": "Negro", "color_hex": "#111111",
            "initial_net_weight_g": 1000, "empty_spool_weight_g": 180, "purchase_price": 1500} | kw
    r = client.post("/api/spools", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_alta_bobina_registra_entrada_y_costo(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla)
    assert s["code"] == "SPL-000001"
    assert Decimal(s["remaining_g"]) == 1000
    assert Decimal(s["cost_per_g"]) == Decimal("1.5")
    assert Decimal(s["remaining_value"]) == Decimal("1500.00")
    mv = client.get(f"/api/spools/{s['id']}/movements", headers=h).json()
    assert [m["kind"] for m in mv] == ["receipt"]
    assert _spool(client, h, pla)["code"] == "SPL-000002"


def test_consumo_descuenta_y_mantiene_historial(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla)
    r = client.post(f"/api/spools/{s['id']}/movements", headers=h, json={"kind": "consumption", "grams": 40})
    assert r.status_code == 201
    assert Decimal(r.json()["quantity_g"]) == -40
    s2 = client.get(f"/api/spools/{s['id']}", headers=h).json()
    assert Decimal(s2["remaining_g"]) == 960
    assert s2["status"] == "in_use"
    assert len(client.get(f"/api/spools/{s['id']}/movements", headers=h).json()) == 2


def test_no_permite_existencia_negativa(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla, initial_net_weight_g=100)
    r = client.post(f"/api/spools/{s['id']}/movements", headers=h, json={"kind": "loss", "grams": 150})
    assert r.status_code == 409
    assert r.json()["detail"]["shortfall_g"] == "50.00"


def test_signos_y_ajustes(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla)
    url = f"/api/spools/{s['id']}/movements"
    assert client.post(url, headers=h, json={"kind": "waste", "grams": -5}).status_code == 409
    assert client.post(url, headers=h, json={"kind": "adjustment", "grams": -10}).status_code == 409  # sin motivo
    assert client.post(url, headers=h, json={"kind": "adjustment", "grams": -10, "reason": "Recuento"}).status_code == 201
    assert client.post(url, headers=h, json={"kind": "recovery", "grams": 3}).status_code == 201
    assert client.post(url, headers=h, json={"kind": "receipt", "grams": 3}).status_code == 409
    assert Decimal(client.get(f"/api/spools/{s['id']}", headers=h).json()["remaining_g"]) == Decimal("993")


def test_reservas_y_disponible(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla, initial_net_weight_g=100)
    r1 = client.post("/api/reservations", headers=h, json={"spool_id": s["id"], "grams": 60})
    assert r1.status_code == 201
    r2 = client.post("/api/reservations", headers=h, json={"spool_id": s["id"], "grams": 50})
    assert r2.status_code == 409
    assert r2.json()["detail"]["available_g"] == "40.00"
    cur = client.get(f"/api/spools/{s['id']}", headers=h).json()
    assert (Decimal(cur["reserved_g"]), Decimal(cur["available_g"])) == (60, 40)
    # Una pérdida no puede comerse gramos reservados.
    r = client.post(f"/api/spools/{s['id']}/movements", headers=h, json={"kind": "loss", "grams": 50})
    assert r.status_code == 409
    rel = client.post(f"/api/reservations/{r1.json()['id']}/release", headers=h)
    assert rel.json()["status"] == "released"
    assert client.post(f"/api/reservations/{r1.json()['id']}/release", headers=h).status_code == 409
    assert Decimal(client.get(f"/api/spools/{s['id']}", headers=h).json()["available_g"]) == 100


def test_conciliacion_de_reserva(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla)
    r = client.post("/api/reservations", headers=h, json={"spool_id": s["id"], "grams": 40,
                                                          "reference_type": "job", "reference_id": "J-1"}).json()
    mv = client.post(f"/api/reservations/{r['id']}/consume", headers=h, json={"actual_grams": 43.5})
    assert mv.status_code == 201
    assert mv.json()["reference_id"] == "J-1"
    cur = client.get(f"/api/spools/{s['id']}", headers=h).json()
    assert Decimal(cur["remaining_g"]) == Decimal("956.5")
    assert Decimal(cur["reserved_g"]) == 0


def test_multicolor_descuenta_por_bobina(client, login, pla):
    """Ejemplo del requerimiento: 25 g negro + 12 g blanco + 8 g rojo = 45 g."""
    h = login(Role.operator)
    negro = _spool(client, h, pla, color_name="Negro")
    blanco = _spool(client, h, pla, color_name="Blanco", color_hex="#FFFFFF")
    rojo = _spool(client, h, pla, color_name="Rojo", color_hex="#CC0000")
    total = Decimal(0)
    for s, g in ((negro, 25), (blanco, 12), (rojo, 8)):
        r = client.post("/api/reservations", headers=h, json={"spool_id": s["id"], "grams": g,
                                                              "reference_type": "job", "reference_id": "J-7"}).json()
        mv = client.post(f"/api/reservations/{r['id']}/consume", headers=h, json={"actual_grams": g}).json()
        total += -Decimal(mv["quantity_g"])
    assert total == 45
    rem = {s["color_name"]: Decimal(client.get(f"/api/spools/{s['id']}", headers=h).json()["remaining_g"])
           for s in (negro, blanco, rojo)}
    assert rem == {"Negro": 975, "Blanco": 988, "Rojo": 992}


def test_pesaje_concilia(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla)
    r = client.post(f"/api/spools/{s['id']}/weigh", headers=h, json={"gross_weight_g": 1100})
    assert r.status_code == 200
    assert Decimal(r.json()["quantity_g"]) == -80  # 1100 - 180 = 920 netos
    assert Decimal(client.get(f"/api/spools/{s['id']}", headers=h).json()["remaining_g"]) == 920


def test_reserva_concurrente_no_duplica_gramos(client, login, pla):
    """Diez reservas simultáneas de 30 g sobre 100 g: solo caben 3."""
    h = login(Role.operator)
    s = _spool(client, h, pla, initial_net_weight_g=100)
    import uuid
    sid = uuid.UUID(s["id"])
    results = []
    barrier = threading.Barrier(10)

    def worker():
        barrier.wait()
        with SessionLocal() as db:
            try:
                inv.reserve(db, spool_id=sid, grams=30, actor_id=None)
                db.commit()
                results.append(True)
            except inv.InsufficientMaterial:
                db.rollback()
                results.append(False)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 3
    cur = client.get(f"/api/spools/{s['id']}", headers=h).json()
    assert Decimal(cur["reserved_g"]) == 90


def test_libro_es_de_solo_insercion(client, login, pla):
    h = login(Role.operator)
    _spool(client, h, pla)
    with pytest.raises(Exception, match="solo inserción"):
        with get_engine().begin() as conn:
            conn.execute(text("UPDATE inventory_movements SET quantity_g = 5000"))
    with pytest.raises(Exception, match="solo inserción"):
        with get_engine().begin() as conn:
            conn.execute(text("DELETE FROM audit_log"))


def test_bobina_baja_y_validaciones(client, login, pla):
    h = login(Role.operator)
    s = _spool(client, h, pla, initial_net_weight_g=90)
    assert client.get(f"/api/spools/{s['id']}", headers=h).json()["is_low"] is True
    assert [x["code"] for x in client.get("/api/spools?low_only=true", headers=h).json()] == [s["code"]]
    bad = {"brand": "X", "material_type_id": pla, "color_name": "N", "initial_net_weight_g": 0, "purchase_price": 1}
    assert client.post("/api/spools", headers=h, json=bad).status_code == 422
    bad2 = bad | {"initial_net_weight_g": 10, "color_hex": "rojo"}
    assert client.post("/api/spools", headers=h, json=bad2).status_code == 422


def test_movimiento_kind_enum():
    assert {m.value for m in MovementKind} == {"receipt", "consumption", "adjustment", "loss", "waste", "recovery"}
