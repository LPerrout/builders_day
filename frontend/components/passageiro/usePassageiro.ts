"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, assinarEventos, ErroApi } from "@/lib/api";
import type { Aviso, LinhaDemo, Previsao } from "@/lib/tipos";

/** Linha e ponto escolhidos, previsão e avisos. Atualiza a cada 15 s e quando um aviso é publicado. */
export function usePassageiro(linhaInicial: string, pontoInicial: string) {
  const [linhas, setLinhas] = useState<LinhaDemo[]>([]);
  const [linha, setLinha] = useState(linhaInicial);
  const [ponto, setPonto] = useState(pontoInicial);
  const [previsao, setPrevisao] = useState<Previsao | null>(null);
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    api
      .linhas()
      .then((ls) => {
        setLinhas(ls);
        setLinha((l) => l || ls[0]?.linha || "");
      })
      .catch(() => setErro("Não foi possível carregar as linhas."));
  }, []);

  const linhaAtual = useMemo(() => linhas.find((l) => l.linha === linha), [linhas, linha]);
  const pontoAtual = linhaAtual?.pontos.find((p) => p.stop_id === ponto);

  useEffect(() => {
    if (linhaAtual && !pontoAtual) setPonto(linhaAtual.pontos[0]?.stop_id ?? "");
  }, [linhaAtual, pontoAtual]);

  const atualizar = useCallback(async () => {
    if (!linha || !ponto) return;
    try {
      const [p, a] = await Promise.all([api.previsao(linha, ponto), api.avisos(linha, ponto)]);
      setPrevisao(p);
      setAvisos(a);
      setErro(null);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Previsão indisponível agora.");
    }
  }, [linha, ponto]);

  useEffect(() => {
    atualizar();
    const t = setInterval(atualizar, 15000);
    const parar = assinarEventos((tipo) => {
      if (tipo === "aviso") atualizar();
    });
    return () => {
      clearInterval(t);
      parar();
    };
  }, [atualizar]);

  return { linhas, linha, setLinha, ponto, setPonto, linhaAtual, pontoAtual, previsao, avisos, erro };
}
