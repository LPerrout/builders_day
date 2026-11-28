"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";
import { AbasOperador } from "@/components/layout/AbasOperador";
import { Cabecalho } from "@/components/layout/Cabecalho";
import { api, assinarEventos, ErroApi } from "@/lib/api";
import { hora, horaSeg } from "@/lib/formato";
import type { ClassePlanejamento, DiagnosticoLinha, Planejamento } from "@/lib/tipos";
import { useSessaoObrigatoria } from "@/lib/useSessaoObrigatoria";

const CLASSE: Record<ClassePlanejamento, { rotulo: string; tom: string }> = {
  reforco: { rotulo: "Reforço", tom: "alta" },
  regulacao: { rotulo: "Regulação", tom: "media" },
  excesso_oferta: { rotulo: "Mais ônibus que o programado", tom: "baixa" },
  ok: { rotulo: "Sem ação", tom: "ok" },
  dados_insuficientes: { rotulo: "Dados insuficientes", tom: "" },
};
const COM_SUGESTAO = new Set<ClassePlanejamento>(["reforco", "regulacao", "excesso_oferta"]);
const STATUS: Record<string, string> = { aceita: "Aceita", descartada: "Descartada" };

const num = (x: number | null) => (x == null ? "—" : x.toLocaleString("pt-BR", { maximumFractionDigits: 1 }));
const duracao = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)}h${String(m % 60).padStart(2, "0")}`);
const chave = (d: DiagnosticoLinha) => `${d.linha}|${d.sentido}`;

/** Planejamento: diagnóstico do dia por linha e sentido, com sugestões de oferta e aprovação humana. */
export default function PaginaPlanejamento() {
  const { pronto, se401 } = useSessaoObrigatoria();
  const [dados, setDados] = useState<Planejamento | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [desligado, setDesligado] = useState(false);
  const [todas, setTodas] = useState(false);
  const [aberta, setAberta] = useState<string | null>(null);
  const [enviando, setEnviando] = useState<string | null>(null);

  const carregar = useCallback(() => {
    api
      .planejamento()
      .then((d) => {
        setDados(d);
        setErro(null);
        setDesligado(false);
      })
      .catch((e) => {
        se401(e);
        if (e instanceof ErroApi && e.status === 404) setDesligado(true);
        else setErro(e instanceof ErroApi ? e.message : "Não foi possível carregar o planejamento.");
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!pronto) return;
    carregar();
    const t = setInterval(carregar, 60000);
    const parar = assinarEventos((tipo) => tipo === "planejamento" && carregar());
    return () => {
      clearInterval(t);
      parar();
    };
  }, [pronto, carregar]);

  const decidir = async (d: DiagnosticoLinha, decisao: "aceitar" | "descartar") => {
    let motivo: string | undefined;
    if (decisao === "descartar") {
      const m = window.prompt("Motivo do descarte (opcional):", "");
      if (m === null) return;
      motivo = m.trim() || undefined;
    }
    setEnviando(chave(d));
    try {
      const nova = await api.decidirPlanejamento(d.linha, d.sentido, decisao, motivo);
      setDados((p) => p && { ...p, linhas: p.linhas.map((x) => (chave(x) === chave(nova) ? nova : x)) });
      setErro(null);
    } catch (e) {
      se401(e);
      setErro(e instanceof ErroApi ? e.message : "Não foi possível registrar a decisão.");
    } finally {
      setEnviando(null);
    }
  };

  if (!pronto) return null;
  const linhas = dados?.linhas.filter((d) => todas || COM_SUGESTAO.has(d.classe)) ?? [];
  const contagem = (c: ClassePlanejamento) => dados?.linhas.filter((d) => d.classe === c).length ?? 0;

  return (
    <>
      <Cabecalho />
      <AbasOperador />
      <main className="pagina">
        <section className="cartao">
          <div className="cartao-cab">
            <div>
              <h2>Diagnóstico do dia</h2>
              {dados && (
                <p className="secundario">
                  {dados.base_texto} ({dados.n_passagens.toLocaleString("pt-BR")} passagens) · {dados.aviso} · atualizado às{" "}
                  {hora(dados.gerado_em)}
                </p>
              )}
            </div>
            {dados && (
              <span className="acoes">
                <label className="secundario">
                  <input type="checkbox" checked={todas} onChange={(e) => setTodas(e.target.checked)} /> Mostrar todas as
                  linhas ({dados.linhas.length})
                </label>
              </span>
            )}
          </div>
          <div className="cartao-corpo tabela-rolavel">
            {erro && <p className="erro">{erro}</p>}
            {desligado ? (
              <p className="secundario">O Planejador está desligado neste ambiente (PLANEJADOR_ATIVO=false).</p>
            ) : dados === null ? (
              <p className="secundario">Carregando…</p>
            ) : (
              <>
                <p className="terciario">
                  {(["reforco", "regulacao", "excesso_oferta", "ok", "dados_insuficientes"] as ClassePlanejamento[])
                    .map((c) => `${CLASSE[c].rotulo}: ${contagem(c)}`)
                    .join(" · ")}
                  {dados.ressalvas.map((r) => (
                    <Fragment key={r}>
                      <br />
                      {r}
                    </Fragment>
                  ))}
                </p>
                {linhas.length === 0 ? (
                  <p className="secundario">
                    Nenhuma linha com sugestão por enquanto. Marque “Mostrar todas as linhas” para ver o diagnóstico completo.
                  </p>
                ) : (
                  <table className="historico planejamento">
                    <thead>
                      <tr>
                        <th>Linha</th>
                        <th>Sentido</th>
                        <th>Classe</th>
                        <th>Intervalo real × programado</th>
                        <th>Casos hoje</th>
                        <th>Veículos ativos</th>
                        <th>Sugestão</th>
                        <th>Decisão</th>
                      </tr>
                    </thead>
                    <tbody>
                      {linhas.map((d) => {
                        const k = chave(d);
                        const x = d.indicadores;
                        const c = x.casos_hoje;
                        return (
                          <Fragment key={k}>
                            <tr className="clicavel" onClick={() => setAberta(aberta === k ? null : k)} aria-expanded={aberta === k}>
                              <td>{d.linha}</td>
                              <td>{d.sentido || "—"}</td>
                              <td>
                                <span className={`etiqueta ${CLASSE[d.classe].tom}`}>{CLASSE[d.classe].rotulo}</span>
                              </td>
                              <td>
                                {num(x.intervalo_real_medio_min)} × {num(x.intervalo_programado_min)} min
                                {x.razao_intervalo != null && <span className="terciario"> · razão {num(x.razao_intervalo)}</span>}
                                <br />
                                <span className="terciario">mediana {num(x.intervalo_real_mediano_min)} min</span>
                              </td>
                              <td>
                                {c.buraco ?? 0} buraco{(c.buraco ?? 0) === 1 ? "" : "s"} · {c.comboio ?? 0} comboio
                                {(c.comboio ?? 0) === 1 ? "" : "s"} · {c.atraso ?? 0} atraso{(c.atraso ?? 0) === 1 ? "" : "s"}
                              </td>
                              <td>{x.veiculos_ativos}</td>
                              <td>
                                {d.sugestao ?? <span className="secundario">{d.motivo_sem_sugestao}</span>}
                                {d.encaminhar_para === "estrategista" && (
                                  <span className="terciario"> · o Estrategista sugere retenções nos casos de comboio</span>
                                )}
                                <br />
                                <span className="terciario">{d.base.texto}</span>
                              </td>
                              <td onClick={(e) => e.stopPropagation()}>
                                {d.decisao ? (
                                  <>
                                    <span className={d.status === "aceita" ? "etiqueta ok" : "etiqueta alta"}>{STATUS[d.status]}</span>
                                    <br />
                                    <span className="terciario">
                                      {d.decisao.operador} às {horaSeg(d.decisao.decidido_em)}
                                      {d.decisao.motivo && ` · ${d.decisao.motivo}`}
                                    </span>
                                  </>
                                ) : d.sugestao && COM_SUGESTAO.has(d.classe) ? (
                                  <span className="acoes">
                                    <button className="botao principal" disabled={enviando === k} onClick={() => decidir(d, "aceitar")}>
                                      Aceitar
                                    </button>
                                    <button className="botao" disabled={enviando === k} onClick={() => decidir(d, "descartar")}>
                                      Descartar
                                    </button>
                                  </span>
                                ) : (
                                  <span className="terciario">—</span>
                                )}
                              </td>
                            </tr>
                            {aberta === k && (
                              <tr className="detalhe">
                                <td colSpan={8}>
                                  {d.casos_exemplo.length === 0 ? (
                                    <span className="secundario">Nenhum caso hoje nesta linha e sentido.</span>
                                  ) : (
                                    <>
                                      <span className="secundario">Casos que sustentam a sugestão: </span>
                                      {d.casos_exemplo.map((id, i) => (
                                        <Fragment key={id}>
                                          {i > 0 && " · "}
                                          <Link href={`/?caso=${encodeURIComponent(id)}`}>{id}</Link>
                                        </Fragment>
                                      ))}
                                    </>
                                  )}
                                  <span className="terciario">
                                    {" "}
                                    · {duracao(d.base.minutos_observados)} observados, {d.base.n_intervalos} intervalos
                                    {x.razao_ultima_hora != null && `, razão na última hora ${num(x.razao_ultima_hora)}`}
                                  </span>
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </>
            )}
          </div>
        </section>
      </main>
    </>
  );
}
