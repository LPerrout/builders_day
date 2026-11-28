"use client";

import { useCallback, useEffect, useState } from "react";
import { api, assinarEventos, ErroApi } from "@/lib/api";
import type { Aviso, LinhaDemo, MapaPonto, Previsao } from "@/lib/tipos";

/** Linha e ponto escolhidos, previsão ao vivo, mapa do ponto e avisos. Atualiza a cada 20 s e quando um aviso sai. */
export function usePassageiro(linhaInicial: string, pontoInicial: string) {
  const [linhas, setLinhas] = useState<LinhaDemo[]>([]);
  const [linha, setLinha] = useState(linhaInicial);
  const [detalheLinha, setDetalheLinha] = useState<LinhaDemo | null>(null);
  const [ponto, setPonto] = useState(pontoInicial);
  const [previsao, setPrevisao] = useState<Previsao | null>(null);
  const [mapa, setMapa] = useState<MapaPonto | null>(null);
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const [erro, setErro] = useState<string | null>(null);
  const [carregando, setCarregando] = useState(true);
  const [atualizadoEm, setAtualizadoEm] = useState<number | null>(null);

  useEffect(() => {
    api
      .linhas()
      .then((ls) => {
        setLinhas(ls);
        setLinha((l) => l || ls[0]?.linha || "");
      })
      .catch(() => setErro("Não foi possível carregar as linhas."));
  }, []);

  useEffect(() => {
    if (!linha) return;
    setDetalheLinha(null);
    api
      .linha(linha)
      .then((d) => {
        setDetalheLinha(d);
        setPonto((p) => (d.pontos.some((x) => x.stop_id === p) ? p : (d.pontos[Math.min(10, d.pontos.length - 1)]?.stop_id ?? "")));
      })
      .catch(() => setErro("Não foi possível carregar os pontos desta linha."));
  }, [linha]);

  const atualizar = useCallback(async () => {
    if (!linha || !ponto) return;
    try {
      const [p, a, m] = await Promise.all([
        api.previsao(linha, ponto),
        api.avisos(linha, ponto),
        api.mapaPonto(linha, ponto).catch(() => null),
      ]);
      setPrevisao(p);
      setAvisos(a);
      setMapa(m);
      setErro(null);
      setAtualizadoEm(Date.now());
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Previsão indisponível agora.");
    } finally {
      setCarregando(false);
    }
  }, [linha, ponto]);

  useEffect(() => {
    setCarregando(true);
    atualizar();
    const t = setInterval(atualizar, 20000);
    const parar = assinarEventos((tipo) => {
      if (tipo === "aviso") atualizar();
    });
    return () => {
      clearInterval(t);
      parar();
    };
  }, [atualizar]);

  const pontoAtual = detalheLinha?.pontos.find((p) => p.stop_id === ponto) ?? null;
  return { linhas, linha, setLinha, detalheLinha, ponto, setPonto, pontoAtual, previsao, mapa, avisos, erro, carregando, atualizadoEm };
}
