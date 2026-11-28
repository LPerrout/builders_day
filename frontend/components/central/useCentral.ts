"use client";

import { useCallback, useEffect, useState } from "react";
import { api, assinarEventos, ErroApi } from "@/lib/api";
import type { CasoDetalhe, CasoResumo, Metricas } from "@/lib/tipos";

/** Estado da Central: fila de casos, caso aberto e indicadores. Atualiza ao vivo (SSE) e a cada 10 s. */
export function useCentral() {
  const [casos, setCasos] = useState<CasoResumo[]>([]);
  const [metricas, setMetricas] = useState<Metricas | null>(null);
  const [selecionado, setSelecionado] = useState<string | null>(null);
  const [caso, setCaso] = useState<CasoDetalhe | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  const recarregar = useCallback(async () => {
    try {
      const [lista, m] = await Promise.all([api.casos(), api.metricas()]);
      setCasos(lista);
      setMetricas(m);
      setErro(null);
      setSelecionado((atual) => atual ?? lista[0]?.id ?? null);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível carregar a fila.");
    }
  }, []);

  useEffect(() => {
    recarregar();
    const t = setInterval(recarregar, 10000);
    const parar = assinarEventos(() => recarregar());
    return () => {
      clearInterval(t);
      parar();
    };
  }, [recarregar]);

  useEffect(() => {
    if (!selecionado) return;
    let ativo = true;
    api
      .caso(selecionado)
      .then((c) => ativo && setCaso(c))
      .catch(() => ativo && setCaso(null));
    return () => {
      ativo = false;
    };
  }, [selecionado, casos]);

  return { casos, metricas, selecionado, setSelecionado, caso, erro, recarregar };
}
