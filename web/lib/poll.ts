"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/*
  Datos que se refrescan solos. Reglas comunes a todas las pantallas:
  - con la pestaña oculta no se consulta; al volver se actualiza enseguida;
  - si una actualización falla se conserva lo que ya se veía y se avisa (`error`), y el aviso
    desaparece con la siguiente que funcione;
  - una respuesta vieja nunca pisa a otra más nueva (p. ej. al cambiar de filtro).
  `load` debe ser estable (useCallback).
*/
export function usePoll<T>(load: () => Promise<T>, everyMs = 30_000) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turn = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++turn.current;
    try {
      const next = await load();
      if (mine !== turn.current) return;
      setData(next);
      setError(null);
    } catch (e) {
      if (mine === turn.current) setError(e instanceof Error ? e.message : "No se pudo actualizar");
    }
  }, [load]);

  /** Deja a la vista lo que devolvió una acción y descarta consultas en vuelo. */
  const replace = useCallback((next: T) => { turn.current++; setData(next); setError(null); }, []);

  useEffect(() => {
    const tick = () => { if (!document.hidden) void reload(); };
    tick();
    const t = setInterval(tick, everyMs);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", tick);
      // eslint-disable-next-line react-hooks/exhaustive-deps -- contador, no un nodo: invalida lo pendiente
      turn.current++;
    };
  }, [reload, everyMs]);

  return { data, error, reload, replace };
}
