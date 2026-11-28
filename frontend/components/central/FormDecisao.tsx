"use client";

import { useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";
import { lerSessao } from "@/lib/sessao";
import type { CasoDetalhe, DecisaoHumana } from "@/lib/tipos";

/** Aprovar, editar ou rejeitar. A decisão fica registrada no nome do operador logado, com horário. */
export function FormDecisao({ caso, onDecidido }: { caso: CasoDetalhe; onDecidido: () => void }) {
  const sugerido = caso.dossie?.texto_sugerido ?? "";
  const [texto, setTexto] = useState(sugerido);
  const [editando, setEditando] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const nome = lerSessao()?.nome ?? "";

  useEffect(() => {
    setTexto(sugerido);
    setEditando(false);
    setErro(null);
  }, [caso.id, sugerido]);

  async function decidir(decisao: DecisaoHumana) {
    setEnviando(true);
    setErro(null);
    try {
      await api.decidir(caso.id, decisao, decisao === "ajustou" ? texto : undefined);
      onDecidido();
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : "Não foi possível registrar a decisão.");
    } finally {
      setEnviando(false);
    }
  }

  const nivel = caso.dossie?.nivel_sugerido === "ativo" ? "aviso direto aos passageiros afetados" : "aviso no app e nos painéis";

  return (
    <section className="cartao destaque-acao" aria-label="Sua decisão">
      <div className="cartao-cab">
        <h2>Sua decisão</h2>
        <span className="terciario">registrada como {nome}</span>
      </div>
      <div className="cartao-corpo">
        {sugerido && !editando && (
          <>
            <span className="secundario">A IA sugere publicar este {nivel}:</span>
            <p className="aviso-sugerido">{sugerido}</p>
          </>
        )}
        {editando && (
          <div className="campo">
            <label htmlFor="texto-final">Texto do aviso</label>
            <textarea id="texto-final" value={texto} maxLength={280} onChange={(e) => setTexto(e.target.value)} />
            <span className="terciario">{texto.length}/280 caracteres</span>
          </div>
        )}
        <div className="acoes">
          {editando ? (
            <>
              <button className="botao principal" disabled={enviando || !texto.trim()} onClick={() => decidir("ajustou")}>
                Publicar com este texto
              </button>
              <button className="botao" disabled={enviando} onClick={() => setEditando(false)}>
                Cancelar
              </button>
            </>
          ) : (
            <>
              <button className="botao principal" disabled={enviando} onClick={() => decidir("aceitou")}>
                {sugerido ? "Aprovar e publicar" : "Concordar"}
              </button>
              {sugerido && (
                <button className="botao" disabled={enviando} onClick={() => setEditando(true)}>
                  Editar texto
                </button>
              )}
              <button className="botao perigo" disabled={enviando} onClick={() => decidir("rejeitou")}>
                Rejeitar alerta
              </button>
            </>
          )}
        </div>
        {erro && <p className="erro">{erro}</p>}
      </div>
    </section>
  );
}
