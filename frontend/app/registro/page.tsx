"use client";

import { useEffect, useState } from "react";
import { AbasOperador } from "@/components/layout/AbasOperador";
import { Cabecalho } from "@/components/layout/Cabecalho";
import { API_URL, api, ErroApi } from "@/lib/api";
import { dataHoraSeg, pct } from "@/lib/formato";
import { TIPO } from "@/lib/textos";
import type { RegistroDecisao } from "@/lib/tipos";
import { useSessaoObrigatoria } from "@/lib/useSessaoObrigatoria";

const DECISAO: Record<string, string> = { aceitou: "Aceitou", ajustou: "Ajustou", rejeitou: "Rejeitou" };
const SUGESTAO: Record<string, string> = { generico: "Alerta geral", ativo: "Aviso aos afetados", nenhum: "Só registrar" };

/** Registro de decisões: o que a IA sugeriu, o que o operador decidiu, quem, quando e com qual modelo. */
export default function Registro() {
  const { pronto, se401 } = useSessaoObrigatoria();
  const [linhas, setLinhas] = useState<RegistroDecisao[] | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    if (!pronto) return;
    const carregar = () =>
      api
        .decisoes()
        .then((d) => {
          setLinhas(d);
          setErro(null);
        })
        .catch((e) => {
          se401(e);
          setErro(e instanceof ErroApi ? e.message : "Não foi possível carregar o registro.");
        });
    carregar();
    const t = setInterval(carregar, 15000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pronto]);

  if (!pronto) return null;
  return (
    <>
      <Cabecalho />
      <AbasOperador />
      <main className="pagina">
        <section className="cartao">
          <div className="cartao-cab">
            <h2>Registro de decisões</h2>
            <span className="acoes">
              <a className="botao" href={`${API_URL}/export/eventos.csv`}>
                Baixar eventos.csv
              </a>
              <a className="botao" href={`${API_URL}/export/decisoes.csv`}>
                Baixar decisoes.csv
              </a>
            </span>
          </div>
          <div className="cartao-corpo tabela-rolavel">
            {erro && <p className="erro">{erro}</p>}
            {linhas === null ? (
              <p className="secundario">Carregando…</p>
            ) : linhas.length === 0 ? (
              <p className="secundario">Nenhuma decisão registrada ainda. Decida um caso na fila e ele aparece aqui.</p>
            ) : (
              <table className="historico">
                <thead>
                  <tr>
                    <th>Hora</th>
                    <th>Caso</th>
                    <th>Linha</th>
                    <th>Tipo</th>
                    <th>Sugestão da IA</th>
                    <th>Decisão</th>
                    <th>Texto final ou motivo</th>
                    <th>Operador</th>
                    <th>Modelos</th>
                  </tr>
                </thead>
                <tbody>
                  {linhas.map((l) => (
                    <tr key={l.id_caso}>
                      <td>{dataHoraSeg(l.decidido_em)}</td>
                      <td>{l.titulo}</td>
                      <td>{l.linha}</td>
                      <td>{TIPO[l.tipo] ?? l.tipo}</td>
                      <td>
                        {SUGESTAO[l.sugestao_ia] ?? l.sugestao_ia}
                        {l.confianca_ia != null && <span className="terciario"> · {pct(l.confianca_ia)}</span>}
                      </td>
                      <td>
                        <span className={l.decisao === "rejeitou" ? "etiqueta alta" : "etiqueta ok"}>{DECISAO[l.decisao]}</span>
                      </td>
                      <td>{l.decisao === "rejeitou" ? l.motivo : l.texto_final}</td>
                      <td>{l.operador}</td>
                      <td className="terciario">
                        investigador: {l.modelo_investigador ?? "—"}
                        <br />
                        crítico: {l.modelo_triagem ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      </main>
    </>
  );
}
