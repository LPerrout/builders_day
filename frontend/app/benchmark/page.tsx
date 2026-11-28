"use client";

import { useEffect, useState } from "react";
import { AbasOperador } from "@/components/layout/AbasOperador";
import { Cabecalho } from "@/components/layout/Cabecalho";
import { api, ErroApi } from "@/lib/api";
import { dataHora, hora, pct } from "@/lib/formato";
import type { LinhaDemo, PrevisaoCongelada, ResumoBenchmark } from "@/lib/tipos";
import { useSessaoObrigatoria } from "@/lib/useSessaoObrigatoria";

const seg = (s: number | null) => (s == null ? "—" : `${s > 0 ? "+" : s < 0 ? "−" : ""}${Math.floor(Math.abs(s) / 60)}min${String(Math.abs(s) % 60).padStart(2, "0")}s`);
const STATUS: Record<PrevisaoCongelada["status"], string> = { aguardando: "Aguardando o ônibus", chegou: "Chegou", sem_chegada: "Não passou no ponto" };

/** Benchmark ao vivo: congela a previsão agora e confere com a chegada real quando o ônibus passa. */
export default function PaginaBenchmark() {
  const { pronto, se401 } = useSessaoObrigatoria();
  const [r, setR] = useState<ResumoBenchmark | null>(null);
  const [linhas, setLinhas] = useState<LinhaDemo[]>([]);
  const [linha, setLinha] = useState("");
  const [detalhe, setDetalhe] = useState<LinhaDemo | null>(null);
  const [ponto, setPonto] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; texto: string } | null>(null);
  const [enviando, setEnviando] = useState(false);

  const carregar = () =>
    api
      .benchmark()
      .then(setR)
      .catch((e) => se401(e));

  useEffect(() => {
    if (!pronto) return;
    carregar();
    api.linhas().then(setLinhas).catch(() => undefined);
    const t = setInterval(carregar, 10000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pronto]);

  useEffect(() => {
    setPonto("");
    setDetalhe(null);
    if (!linha) return;
    api.linha(linha).then(setDetalhe).catch(() => setDetalhe(null));
  }, [linha]);

  async function congelar() {
    setEnviando(true);
    setMsg(null);
    try {
      const res = await api.congelar(linha, ponto);
      setMsg({ ok: true, texto: `Previsão congelada para ${res.previsoes.length} ${res.previsoes.length === 1 ? "ônibus" : "ônibus"}. A chegada real é conferida sozinha.` });
      carregar();
    } catch (e) {
      se401(e);
      setMsg({ ok: false, texto: e instanceof ErroApi ? e.message : "Não consegui congelar agora." });
    } finally {
      setEnviando(false);
    }
  }

  if (!pronto) return null;
  const ref = r?.referencias;

  return (
    <>
      <Cabecalho />
      <AbasOperador />
      <main className="pagina metricas">
        <div className="metricas-cab">
          <h1>Benchmark da previsão de chegada</h1>
          <span className="terciario">ao vivo · a régua do desafio: erro de até 2 min</span>
        </div>

        <section className="cartao">
          <div className="cartao-cab">
            <h2>Congelar a previsão de agora</h2>
          </div>
          <div className="cartao-corpo">
            <p className="secundario">
              Guarda o que a plataforma prevê agora para cada ônibus a caminho do ponto. Quando o ônibus passar, a chegada real (do GPS ao vivo) é
              comparada com a previsão congelada. Além disso, a cada 5 min o sistema congela sozinho as linhas de destaque.
            </p>
            <div className="form-benchmark">
              <label className="campo">
                <span>Linha</span>
                <select value={linha} onChange={(e) => setLinha(e.target.value)}>
                  <option value="">Escolha a linha</option>
                  {linhas.map((l) => (
                    <option key={l.linha} value={l.linha}>
                      {l.linha} · {l.nome}
                    </option>
                  ))}
                </select>
              </label>
              <label className="campo">
                <span>Ponto</span>
                <select value={ponto} onChange={(e) => setPonto(e.target.value)} disabled={!detalhe}>
                  <option value="">{linha && !detalhe ? "Carregando pontos…" : "Escolha o ponto"}</option>
                  {(detalhe?.pontos ?? []).map((p) => (
                    <option key={p.stop_id} value={p.stop_id}>
                      {p.stop_name} · sentido {p.sentido}
                    </option>
                  ))}
                </select>
              </label>
              <button className="botao principal" disabled={!linha || !ponto || enviando} onClick={congelar}>
                {enviando ? "Congelando…" : "Congelar previsão agora"}
              </button>
            </div>
            {msg && <p className={msg.ok ? "ok-texto" : "erro"}>{msg.texto}</p>}
          </div>
        </section>

        <section className="indicadores">
          <div className="cartao indicador">
            <span className="rotulo">Chegadas dentro de 2 min</span>
            <span className="valor">
              {r?.dentro_2min != null ? pct(r.dentro_2min) : "—"} <small>meta {ref ? pct(ref.meta_prefeitura) : "90%"}</small>
            </span>
            <span className="barra meta">
              <i style={{ width: `${Math.round((r?.dentro_2min ?? 0) * 100)}%` }} />
              {ref && <em style={{ left: pct(ref.meta_prefeitura) }} title="meta da Prefeitura" />}
            </span>
            <span className="terciario">
              linha de base {ref ? pct(ref.linha_de_base) : "41%"} · regra de bolso {ref ? pct(ref.regra_de_bolso) : "46%"}
            </span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Dentro da faixa P10–P90</span>
            <span className="valor">
              {r?.dentro_da_faixa != null ? pct(r.dentro_da_faixa) : "—"} <small>ideal 80%</small>
            </span>
            <span className="terciario">a faixa mostrada ao passageiro deveria conter 8 de cada 10 chegadas</span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Erro mediano · viés</span>
            <span className="valor">{r?.erro_mediano_s != null ? seg(r.erro_mediano_s).replace("+", "") : "—"}</span>
            <span className="terciario">
              viés {seg(r?.vies_s ?? null)} {r?.vies_s != null ? (r.vies_s > 0 ? "(ônibus chegam depois do previsto)" : "(ônibus chegam antes do previsto)") : ""}
            </span>
          </div>
          <div className="cartao indicador">
            <span className="rotulo">Amostras</span>
            <span className="valor">{r?.chegaram ?? 0}</span>
            <span className="terciario">
              {r ? `${r.congeladas} congeladas · ${r.aguardando} aguardando · ${r.sem_chegada} não passaram` : ""}
            </span>
          </div>
        </section>

        <div className="grade-detalhe">
          <section className="cartao" aria-label="Acerto por horizonte">
            <div className="cartao-cab">
              <h2>Acerto por horizonte</h2>
              <span className="terciario">quanto mais longe, mais difícil</span>
            </div>
            <div className="cartao-corpo tabela-rolavel">
              <table className="historico">
                <thead>
                  <tr>
                    <th>Previsão feita com</th>
                    <th>Amostras</th>
                    <th>Dentro de 2 min</th>
                  </tr>
                </thead>
                <tbody>
                  {(r?.por_horizonte ?? []).map((h) => (
                    <tr key={h.horizonte}>
                      <td>{h.horizonte} de antecedência</td>
                      <td className="num">{h.amostras}</td>
                      <td className="num">{h.dentro_2min != null ? pct(h.dentro_2min) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="cartao" aria-label="Acerto por linha">
            <div className="cartao-cab">
              <h2>Acerto por linha</h2>
            </div>
            <div className="cartao-corpo tabela-rolavel">
              {(r?.por_linha.length ?? 0) === 0 ? (
                <p className="secundario">Ainda sem chegadas conferidas. Elas aparecem conforme os ônibus passam nos pontos.</p>
              ) : (
                <table className="historico">
                  <thead>
                    <tr>
                      <th>Linha</th>
                      <th>Amostras</th>
                      <th>Dentro de 2 min</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r!.por_linha.map((l) => (
                      <tr key={l.linha}>
                        <td>
                          <span className="letreiro-linha pequeno">{l.linha}</span>
                        </td>
                        <td className="num">{l.amostras}</td>
                        <td className="num">{l.dentro_2min != null ? pct(l.dentro_2min) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </section>
        </div>

        <section className="cartao" aria-label="Previsões congeladas">
          <div className="cartao-cab">
            <h2>Previsões congeladas</h2>
            <span className="terciario">as mais recentes primeiro</span>
          </div>
          <div className="cartao-corpo tabela-rolavel">
            {(r?.lotes.length ?? 0) === 0 ? (
              <p className="secundario">Nenhuma previsão congelada ainda. Use o formulário acima ou aguarde o congelamento automático.</p>
            ) : (
              <table className="historico">
                <thead>
                  <tr>
                    <th>Congelada em</th>
                    <th>Linha · ponto</th>
                    <th>Ônibus</th>
                    <th>Previsto (P10–P90)</th>
                    <th>Real</th>
                    <th>Erro</th>
                    <th>Situação</th>
                  </tr>
                </thead>
                <tbody>
                  {r!.lotes.flatMap((l) =>
                    l.previsoes.map((p) => (
                      <tr key={p.id}>
                        <td>{dataHora(p.congelado_em)}</td>
                        <td>
                          <b>{p.linha}</b> · {p.stop_name}
                        </td>
                        <td className="num">{p.id_veiculo}</td>
                        <td className="num">
                          {hora(p.p50)} <span className="terciario">({hora(p.p10)}–{hora(p.p90)})</span>
                        </td>
                        <td className="num">{p.chegada_real ? hora(p.chegada_real) : "—"}</td>
                        <td className="num">{seg(p.erro_s)}</td>
                        <td>
                          <span className={`etiqueta ${p.acertou ? "ok" : p.acertou === false ? "alta" : ""}`}>
                            {p.status === "chegou" ? (p.acertou ? "✓ Acertou" : "✗ Errou") : STATUS[p.status]}
                          </span>
                        </td>
                      </tr>
                    )),
                  )}
                </tbody>
              </table>
            )}
          </div>
        </section>
        <p className="terciario referencias">
          Chegada real = passagem do ônibus pelo ponto calculada do GPS ao vivo (o mesmo método das chegadas observadas da organização). Erro = chegada real −
          previsão P50. Tudo gravado no PostgreSQL (tabela <code>previsoes_congeladas</code>).
        </p>
      </main>
    </>
  );
}
