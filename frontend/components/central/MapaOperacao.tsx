"use client";

import { useEffect, useMemo, useState } from "react";
import { Mapa } from "@/components/mapa/Mapa";
import { AvisoCobertura } from "./Indicadores";
import { api, ErroApi } from "@/lib/api";
import type { CasoDetalhe, MapaLinha } from "@/lib/tipos";

/** Mapa ao vivo da linha do caso: trajeto oficial (GTFS), ônibus agora (GTFS-RT) e chuva (Alerta Rio). */
export function MapaOperacao({ caso, onDados }: { caso: CasoDetalhe; onDados: (m: MapaLinha | null) => void }) {
  const [dados, setDados] = useState<MapaLinha | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    let ativo = true;
    setDados(null);
    const carregar = async () => {
      try {
        const m = await api.mapaLinha(caso.linha, caso.stop_id);
        if (!ativo) return;
        setDados(m);
        onDados(m);
        setErro(null);
      } catch (e) {
        if (!ativo) return;
        setErro(e instanceof ErroApi ? e.message : "Mapa indisponível agora.");
        onDados(null);
      }
    };
    carregar();
    const t = setInterval(carregar, 30000);
    return () => {
      ativo = false;
      clearInterval(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caso.linha, caso.stop_id]);

  const sentidoDoCaso = (caso.sentido ?? "").toLowerCase();
  const tracados = useMemo(
    () =>
      (dados?.tracados ?? []).map((t) => ({
        pontos: t.pontos,
        destaque: !sentidoDoCaso || t.destino.toLowerCase().includes(sentidoDoCaso) || sentidoDoCaso.includes(t.destino.toLowerCase()),
        rotulo: `${dados?.linha} → ${t.destino}`,
      })),
    [dados, sentidoDoCaso],
  );
  const paradas = useMemo(() => {
    const i = tracados.findIndex((t) => t.destaque);
    return i >= 0 && dados ? dados.tracados[i].paradas : [];
  }, [dados, tracados]);

  const r = dados?.resumo_frota;
  return (
    <section className="cartao" aria-label="Mapa ao vivo da linha">
      <div className="cartao-cab">
        <h2>Linha {caso.linha} agora</h2>
        <span className="fontes-mapa">
          {dados && <AvisoCobertura c={dados} />}
          <span className="terciario">Trajeto: GTFS SMTR · Ônibus: {dados?.fonte_posicoes_nome ?? "…"} · Chuva: Alerta Rio</span>
        </span>
      </div>
      <div className="cartao-corpo">
        {erro && <p className="erro">{erro}</p>}
        <Mapa
          tracados={tracados}
          paradas={paradas}
          veiculos={dados?.veiculos ?? []}
          chuva={dados?.chuva_proxima ?? []}
          foco={dados?.ponto_referencia ?? null}
          rotuloFoco={caso.stop_name ? `Caso: ${caso.stop_name}` : undefined}
          chaveVista={`${caso.id}`}
        />
        <div className="legenda">
          <span><i className="pino movimento" /> Em movimento {r ? `(${r.movimento})` : ""}</span>
          <span><i className="pino parado" /> Parado {r ? `(${r.parado})` : ""}</span>
          <span><i className="pino ponto_final" /> No ponto final {r ? `(${r.ponto_final})` : ""}</span>
          <span><i className="pino indefinido" /> Pouco histórico {r ? `(${r.indefinido})` : ""}</span>
          <span><i className="traco" /> Sentido do caso</span>
          <span><i className="traco outro" /> Outro sentido</span>
        </div>
      </div>
    </section>
  );
}
