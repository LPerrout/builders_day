"use client";

import { useEffect, useState } from "react";
import { AbasOperador } from "@/components/layout/AbasOperador";
import { Cabecalho } from "@/components/layout/Cabecalho";
import { Serie } from "@/components/metricas/Serie";
import { api } from "@/lib/api";
import { pct } from "@/lib/formato";
import { ETAPA, STATUS, TIPO } from "@/lib/textos";
import type { FotoMetricas, PainelMetricas, StatusCaso, TipoEvento } from "@/lib/tipos";
import { useSessaoObrigatoria } from "@/lib/useSessaoObrigatoria";

const JANELAS = [1, 6, 24];
const FUNIL: [string, string][] = [
  ["detectados", "Detectados pela Sentinela"],
  ["investigados_pela_ia", "Investigados pela IA"],
  ["revisados_pelo_critico", "Revisados pelo Crítico"],
  ["enviados_ao_operador", "Enviados ao operador"],
  ["decididos_pelo_operador", "Decididos pelo operador"],
  ["publicados", "Avisos publicados"],
];
const usd = (n: number) => `US$ ${n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`;
const inteiro = (n: number) => Math.round(n).toLocaleString("pt-BR");

/** Métricas da operação e da IA: agora, ao longo do tempo (gravado no Postgres) e por operador e agente. */
export default function PaginaMetricas() {
  const { pronto, se401 } = useSessaoObrigatoria();
  const [p, setP] = useState<PainelMetricas | null>(null);
  const [horas, setHoras] = useState(6);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    if (!pronto) return;
    const carregar = () =>
      api
        .painel(horas)
        .then((r) => {
          setP(r);
          setErro(null);
        })
        .catch((e) => {
          se401(e);
          setErro("Não consegui atualizar as métricas. Tentando de novo em instantes.");
        });
    carregar();
    const t = setInterval(carregar, 15000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pronto, horas]);

  if (!pronto) return null;
  const m = p?.metricas;
  const a = p?.atual;
  // a série termina sempre no valor de agora (a última foto gravada pode ter até 1 min)
  const fotos = p ? [...p.historico, { ...p.atual, em: p.agora }] : [];
  const serie = (campo: keyof FotoMetricas) => fotos.map((f) => ({ em: f.em, valor: (f[campo] as number | null) ?? null }));
  const topoFunil = Math.max(1, p?.funil.detectados ?? 1);

  return (
    <>
      <Cabecalho />
      <AbasOperador />
      <main className="pagina metricas">
        <div className="metricas-cab">
          <h1>Métricas da operação</h1>
          <div className="segmentos" role="tablist" aria-label="Janela de tempo">
            {JANELAS.map((h) => (
              <button key={h} role="tab" aria-selected={horas === h} onClick={() => setHoras(h)}>
                {h} h
              </button>
            ))}
          </div>
          {p && (
            <span className={`etiqueta ${p.banco.ligado && p.banco.ok ? "ok" : p.banco.ligado ? "alta" : ""}`} title={p.banco.erro ?? ""}>
              {p.banco.ligado ? (p.banco.ok ? "● Histórico gravado no PostgreSQL" : "▲ Banco com falha: gravando ao voltar") : "○ Sem banco: histórico só desta sessão"}
            </span>
          )}
        </div>
        {erro && <p className="erro">{erro}</p>}

        <section className="indicadores">
          <div className="cartao indicador">
            <span className="rotulo">Aguardando você</span>
            <span className="valor">{a?.aguardando_operador ?? "—"}</span>
            <span className="terciario">{a ? `${a.casos_abertos} casos abertos no total` : ""}</span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Carga do operador (última hora)</span>
            <span className="valor">
              {m?.casos_para_operador_ultima_hora ?? "—"} <small>de no máximo {m?.meta_casos_por_hora ?? 6}</small>
            </span>
            <span className="terciario">referência EEMUA 191: menos de 1 alarme a cada 10 min</span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Concordância IA × operador</span>
            <span className="valor">
              {m?.concordancia_ia_operador != null ? pct(m.concordancia_ia_operador) : "—"} <small>meta 85%</small>
            </span>
            <span className="barra meta">
              <i style={{ width: `${Math.round((m?.concordancia_ia_operador ?? 0) * 100)}%` }} />
              <em style={{ left: "85%" }} title="meta 85%" />
            </span>
            <span className="terciario">
              {m && a ? `${m.decisoes_total} decisões · ${a.aceitas_sem_ajuste != null ? pct(a.aceitas_sem_ajuste) : "—"} aceitas sem ajuste` : ""}
            </span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Custo da IA</span>
            <span className="valor">{a ? usd(a.custo_ia_usd) : "—"}</span>
            <span className="terciario">
              {a && a.casos_investigados > 0 ? `${usd(a.custo_ia_usd / a.casos_investigados)} por caso investigado` : "nenhum caso investigado ainda"}
            </span>
          </div>
        </section>

        <section className="grade-series" aria-label="Séries no tempo">
          <Serie titulo="Aguardando o operador" pontos={serie("aguardando_operador")} formatar={inteiro} />
          <Serie titulo="Casos abertos" pontos={serie("casos_abertos")} formatar={inteiro} />
          <Serie
            titulo="Concordância IA × operador"
            pontos={serie("concordancia_ia_operador")}
            formatar={(v) => pct(v)}
            meta={{ valor: 0.85, rotulo: "meta 85%" }}
          />
          <Serie titulo="Custo acumulado da IA" pontos={serie("custo_ia_usd")} formatar={usd} />
        </section>

        <div className="grade-detalhe">
          <section className="cartao" aria-label="Funil dos agentes">
            <div className="cartao-cab">
              <h2>Do GPS ao passageiro</h2>
              <span className="terciario">desde que o sistema ligou</span>
            </div>
            <div className="cartao-corpo">
              <ul className="funil">
                {FUNIL.map(([k, rotulo]) => {
                  const v = p?.funil[k] ?? 0;
                  return (
                    <li key={k}>
                      <span>{rotulo}</span>
                      <span className="funil-barra" aria-hidden>
                        <i style={{ width: `${Math.max(v > 0 ? 1.5 : 0, (v / topoFunil) * 100)}%` }} />
                      </span>
                      <b className="num">{v.toLocaleString("pt-BR")}</b>
                    </li>
                  );
                })}
              </ul>
              {p && (
                <p className="terciario">
                  Situação dos casos:{" "}
                  {Object.entries(p.status)
                    .map(([s, n]) => `${STATUS[s as StatusCaso] ?? s} ${n}`)
                    .join(" · ") || "nenhum"}
                </p>
              )}
            </div>
          </section>

          <section className="cartao" aria-label="Agentes">
            <div className="cartao-cab">
              <h2>Agentes</h2>
              <span className="terciario">passos, tempo e custo</span>
            </div>
            <div className="cartao-corpo tabela-rolavel">
              <table className="historico">
                <thead>
                  <tr>
                    <th>Agente</th>
                    <th>Passos</th>
                    <th>Tempo médio</th>
                    <th>Tokens</th>
                    <th>Custo</th>
                  </tr>
                </thead>
                <tbody>
                  {(p?.por_agente ?? []).map((g) => (
                    <tr key={g.agente}>
                      <td>{ETAPA[g.agente] ?? g.agente}</td>
                      <td className="num">{g.passos.toLocaleString("pt-BR")}</td>
                      <td className="num">{g.ms_medio != null ? `${g.ms_medio.toLocaleString("pt-BR")} ms` : "—"}</td>
                      <td className="num">{g.tokens.toLocaleString("pt-BR")}</td>
                      <td className="num">{g.custo_usd > 0 ? usd(g.custo_usd) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="cartao" aria-label="Operadores">
            <div className="cartao-cab">
              <h2>Operadores</h2>
              <span className="terciario">decisões e tempo até decidir</span>
            </div>
            <div className="cartao-corpo tabela-rolavel">
              {(p?.por_operador.length ?? 0) === 0 ? (
                <p className="secundario">Nenhuma decisão ainda. Decida um caso na Central e ele entra aqui.</p>
              ) : (
                <table className="historico">
                  <thead>
                    <tr>
                      <th>Operador</th>
                      <th>Decisões</th>
                      <th>Aceitou · ajustou · rejeitou</th>
                      <th>Concordância</th>
                      <th>Mediana até decidir</th>
                    </tr>
                  </thead>
                  <tbody>
                    {p!.por_operador.map((o) => (
                      <tr key={o.operador}>
                        <td>{o.operador}</td>
                        <td className="num">{o.decisoes}</td>
                        <td className="num">
                          {o.aceitou} · {o.ajustou} · {o.rejeitou}
                        </td>
                        <td className="num">{o.concordancia != null ? pct(o.concordancia) : "—"}</td>
                        <td className="num">{o.mediana_ate_decisao_min != null ? `${o.mediana_ate_decisao_min.toLocaleString("pt-BR")} min` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {(p?.rejeicoes_recentes.length ?? 0) > 0 && (
                <>
                  <h3 className="subtitulo">Rejeições recentes (o Aprendiz aprende com elas)</h3>
                  <ul className="lista-simples">
                    {p!.rejeicoes_recentes.map((r) => (
                      <li key={r.caso}>
                        <span>
                          <b>{r.linha}</b> · {r.motivo ?? "sem motivo"}
                        </span>
                        <span className="terciario">{r.operador}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          </section>

          <section className="cartao" aria-label="Linhas com mais casos">
            <div className="cartao-cab">
              <h2>Linhas com mais casos</h2>
            </div>
            <div className="cartao-corpo tabela-rolavel">
              <table className="historico">
                <thead>
                  <tr>
                    <th>Linha</th>
                    <th>Casos</th>
                    <th>Avisos</th>
                    <th>Tipos</th>
                  </tr>
                </thead>
                <tbody>
                  {(p?.linhas ?? []).map((l) => (
                    <tr key={l.linha}>
                      <td>
                        <span className="letreiro-linha pequeno">{l.linha}</span>
                      </td>
                      <td className="num">{l.casos}</td>
                      <td className="num">{l.publicados}</td>
                      <td className="terciario">
                        {Object.entries(l.tipos)
                          .map(([t, n]) => `${TIPO[t as TipoEvento] ?? t} ${n}`)
                          .join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <p className="terciario referencias">
          Uma foto da operação por minuto, gravada no PostgreSQL (tabela <code>metricas_snapshot</code>), junto com casos, passos dos agentes,
          decisões e avisos. Meta de concordância IA × operador: 85%. Carga máxima: 6 casos por hora por operador.
        </p>
      </main>
    </>
  );
}
