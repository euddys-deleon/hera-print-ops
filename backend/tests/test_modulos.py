"""Costos, proyectos, láser, mantenimiento e informes."""

from datetime import UTC, datetime, timedelta

from app.models import Role
from tests.test_requests import NUEVA, registrar

MAQ = {"name": "AD5M taller", "manufacturer": "Flashforge", "model": "Adventurer 5M Pro", "kind": "fdm",
       "connector": "manual", "build_x_mm": 220, "build_y_mm": 220, "build_z_mm": 220}


def _bobina(client, h, pla, precio="1200", peso="1000"):
    r = client.post("/api/spools", headers=h, json={
        "brand": "Marca", "material_type_id": pla, "color_name": "Blanco", "initial_net_weight_g": peso,
        "purchase_price": precio})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_costos_estimados_sin_inventar(client, login, pla):
    _, ana = registrar(client)
    admin = login(Role.admin)
    a = client.post("/api/requests", headers=ana, json={**NUEVA, "material": "PLA"}).json()
    assert a["cost"] is None  # el solicitante no ve costos
    r = client.get(f"/api/requests/{a['id']}", headers=admin).json()
    assert r["cost"]["estimated"]["total"] is None
    assert "gramos" in r["cost"]["estimated"]["missing"]

    client.put("/api/requests/cost-settings", headers=admin, json={
        "machine_hour_rate": "50", "laser_hour_rate": "80", "labor_hour_rate": "200", "overhead_pct": "10"})
    # Sin bobinas de PLA no hay precio por gramo: no se inventa.
    r = client.patch(f"/api/requests/{a['id']}/cost", headers=admin,
                     json={"est_grams": "100", "est_machine_hours": "2", "est_labor_hours": "0.5"}).json()
    assert r["cost"]["estimated"]["total"] is None and r["cost"]["cost_per_gram"] is None
    _bobina(client, admin, pla)  # 1,20 por gramo
    r = client.get(f"/api/requests/{a['id']}", headers=admin).json()
    e = r["cost"]["estimated"]
    assert r["cost"]["cost_per_gram_source"] == "promedio de bobinas PLA"
    assert e["material"] == "120.00" and e["machine"] == "100.00" and e["labor"] == "100.00"
    assert e["overhead"] == "32.00" and e["total"] == "352.00"
    # Bobina concreta: usa su precio.
    sid = _bobina(client, admin, pla, precio="2000")
    r = client.patch(f"/api/requests/{a['id']}/cost", headers=admin, json={"cost_spool_id": sid}).json()
    assert r["cost"]["estimated"]["material"] == "200.00"
    # Operación no ve ni toca costos.
    op = login(Role.operator)
    assert client.get(f"/api/requests/{a['id']}", headers=op).json()["cost"] is None
    assert client.patch(f"/api/requests/{a['id']}/cost", headers=op, json={"est_grams": "1"}).status_code == 403
    assert client.get("/api/requests/cost-settings", headers=ana).status_code == 403


def test_laser(client, login):
    _, ana = registrar(client)
    admin = login(Role.admin)
    r = client.post("/api/requests", headers=ana, json={**NUEVA, "process": "laser"})
    assert r.status_code == 422  # falta corte/grabado
    a = client.post("/api/requests", headers=ana, json={**NUEVA, "process": "laser", "laser_operation": "engrave",
                                                       "material": "MDF 3 mm"}).json()
    assert a["process"] == "laser" and a["laser_operation"] == "engrave"
    b = client.post("/api/requests", headers=ana, json=NUEVA).json()
    assert b["laser_operation"] is None
    assert [x["id"] for x in client.get("/api/requests/queue?process=laser", headers=admin).json()] == [a["id"]]
    # Posición en la cola común (una sola cola de trabajo).
    assert client.get("/api/requests/queue?process=print_3d", headers=admin).json()[0]["ahead"] == 1
    client.put("/api/requests/cost-settings", headers=admin, json={
        "machine_hour_rate": "50", "laser_hour_rate": "80", "labor_hour_rate": "200", "overhead_pct": "0"})
    r = client.patch(f"/api/requests/{a['id']}/cost", headers=admin,
                     json={"est_machine_hours": "1", "est_labor_hours": "1"}).json()
    assert r["cost"]["estimated"]["total"] == "280.00" and r["cost"]["estimated"]["material"] is None


def test_proyectos(client, login):
    _, ana = registrar(client)
    admin = login(Role.admin)
    p = client.post("/api/projects", headers=admin, json={"name": "Feria 2027", "client": "Constructora"})
    assert p.status_code == 201
    pid = p.json()["id"]
    a = client.post("/api/requests", headers=ana, json=NUEVA).json()
    assert client.patch(f"/api/requests/{a['id']}/project", headers=ana, json={"project_id": pid}).status_code == 403
    r = client.patch(f"/api/requests/{a['id']}/project", headers=admin, json={"project_id": pid}).json()
    assert r["project_name"] == "Feria 2027"
    assert client.get(f"/api/requests/{a['id']}", headers=ana).json()["project_name"] is None
    s = client.get(f"/api/projects/{pid}", headers=admin).json()
    assert s["requests_total"] == 1 and s["progress_pct"] == 5
    assert len(client.get(f"/api/requests/queue?project_id={pid}", headers=admin).json()) == 1
    assert client.get("/api/projects", headers=login(Role.operator)).status_code == 403


def test_mantenimiento(client, login):
    admin, op, viewer = login(Role.admin), login(Role.operator), login(Role.viewer)
    pid = client.post("/api/printers", headers=admin, json=MAQ).json()["id"]
    t = client.post("/api/maintenance/tasks", headers=admin,
                    json={"printer_id": pid, "name": "Limpiar boquilla", "interval_days": 30})
    assert t.status_code == 201 and t.json()["state"] == "ok" and t.json()["days_left"] == 30
    tid = t.json()["id"]
    assert client.post("/api/maintenance/tasks", headers=op,
                       json={"printer_id": pid, "name": "X", "interval_days": 3}).status_code == 403
    # Registro con fecha antigua: la tarea queda vencida.
    old = (datetime.now(UTC) - timedelta(days=40)).isoformat()
    r = client.post("/api/maintenance/logs", headers=op, json={
        "printer_id": pid, "task_id": tid, "summary": "Limpieza", "done_at": old})
    assert r.status_code == 201, r.text
    tasks = client.get("/api/maintenance/tasks", headers=viewer).json()
    assert tasks[0]["state"] == "overdue"
    client.post("/api/maintenance/logs", headers=op, json={"printer_id": pid, "task_id": tid, "summary": "Limpieza"})
    assert client.get("/api/maintenance/tasks", headers=viewer).json()[0]["state"] == "ok"
    # Correctivo con costo y parada; fecha futura rechazada.
    r = client.post("/api/maintenance/logs", headers=op, json={
        "printer_id": pid, "kind": "corrective", "summary": "Cambio de hotend", "cost": "1500", "downtime_hours": "3"})
    assert r.json()["by"] == "Usuario operator"
    fut = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    assert client.post("/api/maintenance/logs", headers=op, json={
        "printer_id": pid, "summary": "x1", "done_at": fut}).status_code == 422
    assert client.post("/api/maintenance/logs", headers=viewer, json={"printer_id": pid, "summary": "xx"}).status_code == 403
    assert len(client.get(f"/api/maintenance/logs?printer_id={pid}", headers=viewer).json()) == 3


def test_informes(client, login):
    _, ana = registrar(client)
    admin = login(Role.admin)
    a = client.post("/api/requests", headers=ana, json={**NUEVA, "title": "=HYPERLINK(1)"}).json()
    for st in ("approved", "queued", "printing", "post_processing", "ready", "delivered"):
        client.post(f"/api/requests/{a['id']}/status", headers=admin, json={"status": st})
    s = client.get("/api/reports/summary?days=30", headers=admin).json()
    assert s["requests"]["created"] == 1 and s["requests"]["delivered"] == 1
    assert s["requests"]["pieces_delivered"] == 2 and s["requests"]["avg_lead_days"] is not None
    assert s["companies"][0]["company"] == "Taller Norte"
    assert s["costs"]["without_actual"] == 1
    csv = client.get("/api/reports/requests.csv", headers=admin)
    assert csv.status_code == 200 and "Taller Norte" in csv.text and "'=HYPERLINK(1)" in csv.text
    assert client.get("/api/reports/summary", headers=ana).status_code == 403
    assert client.get("/api/reports/summary", headers=login(Role.operator)).status_code == 403
