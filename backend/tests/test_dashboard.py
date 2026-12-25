from decimal import Decimal

from app.models import Role


def test_dashboard_vacio_no_inventa(client, login):
    h = login(Role.viewer)
    d = client.get("/api/dashboard", headers=h).json()
    assert d["printers"]["registered"] == 0
    # Quien solo consulta no ve la cola: se dice, no se muestra un cero inventado.
    assert d["requests"]["available"] is False and "queued" not in d["requests"]
    assert d["materials"]["remaining_g"] == "0"
    assert d["economics"]["inventory_value"] == "0.00"


def test_dashboard_con_datos(client, login, pla):
    h = login(Role.admin)
    client.post("/api/printers", headers=h, json={
        "name": "AD5M Pro", "manufacturer": "Flashforge", "model": "Adventurer 5M Pro", "kind": "fdm",
        "connector": "flashforge_http", "ip_address": "192.168.1.50"})
    s = client.post("/api/spools", headers=h, json={
        "brand": "M", "material_type_id": pla, "color_name": "Negro", "initial_net_weight_g": 1000,
        "purchase_price": 1500}).json()
    client.post("/api/spools", headers=h, json={
        "brand": "M", "material_type_id": pla, "color_name": "Blanco", "initial_net_weight_g": 80,
        "purchase_price": 200})
    client.post(f"/api/spools/{s['id']}/movements", headers=h, json={"kind": "consumption", "grams": 40})
    client.post("/api/reservations", headers=h, json={"spool_id": s["id"], "grams": 100})
    d = client.get("/api/dashboard", headers=h).json()
    assert d["printers"]["by_state"] == {"unverified": 1}
    m = d["materials"]
    assert Decimal(m["remaining_g"]) == 1040 and Decimal(m["reserved_g"]) == 100
    assert Decimal(m["available_g"]) == 940
    assert [x["color_name"] for x in m["low_spools"]] == ["Blanco"]
    assert m["by_material"][0]["below_minimum"] is False  # 1040 >= 500
    assert Decimal(d["economics"]["inventory_value"]) == Decimal("1640.00")  # 960*1.5 + 80*2.5
    assert d["economics"]["last_30_days"]["consumption"] == {"grams": "40.00", "cost": "60.00"}
    assert d["activity"][0]["action"] == "inventory.reserve"
