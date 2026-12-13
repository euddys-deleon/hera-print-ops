"""Eventos de HERA hacia herramientas externas (webhooks firmados).

Los eventos se publican después de confirmar la transacción y se entregan en segundo
plano para no frenar la operación. Cada entrega queda registrada en
`integration_deliveries`. Un fallo de entrega nunca revierte la acción original.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
from sqlalchemy import select

from ..db import SessionLocal
from ..models import Integration, IntegrationDelivery, IntegrationKind
from . import outbound

log = logging.getLogger("hera.events")

# Catálogo de eventos que una conexión de tipo webhook puede suscribir.
EVENTS: dict[str, str] = {
    "inventario.movimiento": "Entrada, consumo, ajuste, pérdida o desperdicio registrado en una bobina",
    "inventario.reserva": "Reserva de material creada, liberada o consumida",
    "inventario.stock_bajo": "Una bobina quedó por debajo de su umbral de alerta",
    "impresora.estado": "Cambió el estado de conexión de una impresora tras una prueba real",
}


class Dispatcher:
    def __init__(self) -> None:
        self.sync = False                       # en pruebas: entregar en el mismo hilo
        self.transport: httpx.BaseTransport | None = None  # en pruebas: transporte simulado
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="hera-webhook")

    def publish(self, event: str, payload: dict[str, Any]) -> None:
        if event not in EVENTS:
            raise ValueError(f"Evento desconocido: {event}")
        if self.sync:
            self._deliver_all(event, payload)
        else:
            self._pool.submit(self._deliver_all, event, payload)

    def _deliver_all(self, event: str, payload: dict[str, Any]) -> None:
        try:
            with SessionLocal() as db:
                targets = db.scalars(select(Integration).where(
                    Integration.kind == IntegrationKind.webhook, Integration.enabled.is_(True))).all()
                for integ in targets:
                    if event not in (integ.events or []):
                        continue
                    try:
                        res = outbound.send_webhook(integ, event, payload, transport=self.transport)
                    except outbound.OutboundError as exc:
                        res = outbound.CallResult(False, None, 0, error=str(exc)[:300])
                    db.add(IntegrationDelivery(integration_id=integ.id, action=event, ok=res.ok,
                                               status_code=res.status_code, duration_ms=res.duration_ms,
                                               error=res.error))
                db.commit()
        except Exception:  # noqa: BLE001 — un webhook nunca debe tumbar el proceso
            log.exception("Fallo al entregar el evento %s", event)


dispatcher = Dispatcher()


def publish(event: str, payload: dict[str, Any]) -> None:
    dispatcher.publish(event, payload)
