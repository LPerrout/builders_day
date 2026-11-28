"use client";

import { useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { lerSessao } from "@/lib/sessao";
import type { CasoDetalhe, DecisaoHumana, NivelAviso } from "@/lib/tipos";

const NIVEIS: { id: NivelAviso; rotulo: string; ajuda: string }[] = [
  { id: "generico", rotulo: "Alerta geral", ajuda: "Aparece no app e nos painéis para quem consultar a linha" },
  { id: "ativo", rotulo: "Aviso aos afetados", ajuda: "Vai direto para quem acompanha esta linha (app e WhatsApp)" },
  { id: "nenhum", rotulo: "Só registrar", ajuda: "Não publica nada para o passageiro" },
];
const MOTIVOS = ["Ruído de GPS", "Irrelevante para o passageiro", "Já resolvido", "Outro"];

type Modo = "inicio" | "ajustar" | "rejeitar";

/** Aceitar, ajustar ou rejeitar. Fica registrado no nome do operador logado, com horário. */
export function FormDecisao({ caso, onDecidido }: { caso: CasoDetalhe; onDecidido: (mensagem: string) => void }) {
  const sugerido = caso.dossie?.texto_sugerido ?? "";
  const nivelSugerido = caso.dossie?.nivel_sugerido ?? "nenhum";
  const [modo, setModo] = useState<Modo>("inicio");
  const [texto, setTexto] = useState(sugerido);
  const [nivel, setNivel] = useState<NivelAviso>(nivelSugerido);
  const [motivo, setMotivo] = useState("");
  const [outro, setOutro] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const nome = lerSessao()?.nome ?? "";

  useEffect(() => {
    setModo("inicio");
    setTexto(sugerido);
    setNivel(nivelSugerido);
    setMotivo("");
    setOutro("");
    setErro(null);
  }, [caso.id, sugerido, nivelSugerido]);

  async function decidir(decisao: DecisaoHumana) {
    setEnviando(true);
    setErro(null);
    try {
      const motivoFinal = motivo === "Outro" ? outro.trim() : motivo;
      await api.decidir(caso.id, decisao, {
        texto_final: decisao === "ajustou" ? texto : undefined,
        nivel: decisao === "ajustou" ? nivel : undefined,
        motivo: decisao === "rejeitou" ? motivoFinal : undefined,
      });
      onDecidido(
        decisao === "rejeitou"
          ? `Alerta da linha ${caso.linha} rejeitado (${motivoFinal}).`
          : (decisao === "ajustou" ? nivel : nivelSugerido) === "nenhum"
            ? `Caso da linha ${caso.linha} registrado sem aviso ao público.`
            : `Aviso da linha ${caso.linha} publicado. Já aparece no app do passageiro.`,
      );
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível registrar a decisão.");
    } finally {
      setEnviando(false);
    }
  }

  const rotuloNivel = NIVEIS.find((n) => n.id === nivelSugerido)?.rotulo ?? "Só registrar";
  const motivoValido = motivo && (motivo !== "Outro" || outro.trim());

  return (
    <section className="cartao destaque-acao" aria-label="Sua decisão">
      <div className="cartao-cab">
        <h2>Sua decisão</h2>
        <span className="terciario">registrada como {nome}</span>
      </div>
      <div className="cartao-corpo">
        {modo === "inicio" && (
          <>
            {sugerido ? (
              <>
                <span className="secundario">
                  A IA sugere: <b>{rotuloNivel}</b>
                </span>
                <p className="aviso-sugerido">{sugerido}</p>
              </>
            ) : (
              <p className="secundario">A IA não sugeriu aviso ao público para este caso.</p>
            )}
            <div className="acoes">
              <button className="botao principal" disabled={enviando} onClick={() => decidir("aceitou")}>
                {sugerido && nivelSugerido !== "nenhum" ? "Aceitar e publicar" : "Aceitar"}
              </button>
              <button className="botao" disabled={enviando} onClick={() => setModo("ajustar")}>
                Ajustar
              </button>
              <button className="botao perigo" disabled={enviando} onClick={() => setModo("rejeitar")}>
                Rejeitar
              </button>
            </div>
          </>
        )}

        {modo === "ajustar" && (
          <>
            <fieldset className="opcoes">
              <legend>Nível do aviso</legend>
              {NIVEIS.map((n) => (
                <label key={n.id} className={nivel === n.id ? "marcada" : ""}>
                  <input type="radio" name="nivel" value={n.id} checked={nivel === n.id} onChange={() => setNivel(n.id)} />
                  <span>
                    <b>{n.rotulo}</b>
                    <span className="terciario">{n.ajuda}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            <div className="campo">
              <label htmlFor="texto-final">Texto para o passageiro</label>
              <textarea id="texto-final" value={texto} maxLength={280} onChange={(e) => setTexto(e.target.value)} />
              <span className="terciario">{texto.length}/280 caracteres</span>
            </div>
            <div className="acoes">
              <button className="botao principal" disabled={enviando || !texto.trim()} onClick={() => decidir("ajustou")}>
                Publicar ajuste
              </button>
              <button className="botao" disabled={enviando} onClick={() => setModo("inicio")}>
                Voltar
              </button>
            </div>
          </>
        )}

        {modo === "rejeitar" && (
          <>
            <fieldset className="opcoes em-linha">
              <legend>Por que rejeitar?</legend>
              {MOTIVOS.map((m) => (
                <label key={m} className={motivo === m ? "marcada" : ""}>
                  <input type="radio" name="motivo" value={m} checked={motivo === m} onChange={() => setMotivo(m)} />
                  <b>{m}</b>
                </label>
              ))}
            </fieldset>
            {motivo === "Outro" && (
              <div className="campo">
                <label htmlFor="motivo-outro">Descreva em poucas palavras</label>
                <input id="motivo-outro" value={outro} maxLength={120} onChange={(e) => setOutro(e.target.value)} />
              </div>
            )}
            <div className="acoes">
              <button className="botao perigo-cheio" disabled={enviando || !motivoValido} onClick={() => decidir("rejeitou")}>
                Confirmar rejeição
              </button>
              <button className="botao" disabled={enviando} onClick={() => setModo("inicio")}>
                Voltar
              </button>
            </div>
          </>
        )}
        {erro && <p className="erro">{erro}</p>}
      </div>
    </section>
  );
}
