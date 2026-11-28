"use client";

import { useEffect, useState } from "react";
import { AbasOperador } from "@/components/layout/AbasOperador";
import { Cabecalho } from "@/components/layout/Cabecalho";
import { api } from "@/lib/api";
import { pct } from "@/lib/formato";
import { ETAPA, TIPO } from "@/lib/textos";
import type { Metricas, TipoEvento } from "@/lib/tipos";
import { useSessaoObrigatoria } from "@/lib/useSessaoObrigatoria";

/** Métricas da operação e da IA, com as referências do desafio. */
export default function PaginaMetricas() {
  const { pronto, se401 } = useSessaoObrigatoria();
  const [m, setM] = useState<Metricas | null>(null);

  useEffect(() => {
    if (!pronto) return;
    const carregar = () => api.metricas().then(setM).catch(se401);
    carregar();
    const t = setInterval(carregar, 15000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pronto]);

  if (!pronto) return null;
  const concordancia = m?.concordancia_ia_operador;
  const tipos = Object.entries(m?.casos_hoje_por_tipo ?? {});
  const etapas = Object.entries(m?.tempo_medio_etapa_ms ?? {}).filter(([k]) => ["sentinela", "investigador", "critico"].includes(k));

  return (
    <>
      <Cabecalho />
      <AbasOperador />
      <main className="pagina">
        <section className="indicadores">
          <div className="cartao indicador">
            <span className="rotulo">Previsões dentro de 2 min</span>
            <span className="valor">{m?.previsao_dentro_2min != null ? pct(m.previsao_dentro_2min) : "—"}</span>
            <span className="terciario">
              {m && m.previsao_amostras > 0 ? `${m.previsao_amostras} previsões avaliadas ao vivo` : "medição ao vivo ainda não ligada"}
            </span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Concordância IA × operador</span>
            <span className="valor">
              {concordancia != null ? pct(concordancia) : "—"} <small>meta 85%</small>
            </span>
            <span className="barra meta">
              <i style={{ width: `${Math.round((concordancia ?? 0) * 100)}%` }} />
              <em style={{ left: "85%" }} title="meta 85%" />
            </span>
            <span className="terciario">{m ? `${m.decisoes_total} decisões` : ""}</span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Casos hoje</span>
            <span className="valor">{tipos.reduce((s, [, n]) => s + n, 0)}</span>
            <span className="terciario">{tipos.map(([t, n]) => `${TIPO[t as TipoEvento] ?? t}: ${n}`).join(" · ") || "nenhum"}</span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Tempo médio por etapa</span>
            <span className="lista-etapas">
              {etapas.length === 0
                ? "—"
                : etapas.map(([k, v]) => (
                    <span key={k}>
                      {ETAPA[k] ?? k}: <b>{v.toLocaleString("pt-BR")} ms</b>
                    </span>
                  ))}
            </span>
          </div>
        </section>
        <p className="terciario referencias">
          Referências do desafio para a previsão de chegada (erro de até 2 min): linha de base 41,4% · regra de bolso 46% · meta da Prefeitura 90%.
          Meta de concordância IA × operador: 85%.
        </p>
      </main>
    </>
  );
}
