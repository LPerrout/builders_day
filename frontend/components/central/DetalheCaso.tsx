"use client";

import Link from "next/link";
import { useState } from "react";
import { Etiqueta } from "@/components/ui/Etiqueta";
import { horaSeg, minutos, nivelConfianca, pct } from "@/lib/formato";
import { PRIORIDADE, STATUS, STATUS_DECIDIVEL, TIPO, VEREDITO } from "@/lib/textos";
import type { CasoDetalhe, MapaLinha } from "@/lib/tipos";
import { Contexto } from "./Contexto";
import { FormDecisao } from "./FormDecisao";
import { FrotaDaLinha } from "./FrotaDaLinha";
import { Historico } from "./Historico";
import { MapaOperacao } from "./MapaOperacao";

/**
 * Caso aberto, na ordem em que o operador pensa:
 * o que aconteceu → onde (mapa ao vivo) → o que a IA encontrou e a revisão → decidir → contexto e frota → histórico.
 */
export function DetalheCaso({ caso, onDecidido }: { caso: CasoDetalhe; onDecidido: (mensagem: string) => void }) {
  const [mapa, setMapa] = useState<MapaLinha | null>(null);
  const nivel = caso.parecer ? nivelConfianca(caso.parecer.votos_a_favor, caso.parecer.votos_total) : null;
  const anormal = caso.observado_min != null && caso.normal_min != null && caso.observado_min > caso.normal_min * 2;
  const podeDecidir = STATUS_DECIDIVEL.has(caso.status) && !caso.decisao;

  return (
    <div className="detalhe">
      <section className="cartao detalhe-cab">
        <div className="etiquetas">
          <Etiqueta tom={caso.prioridade}>{PRIORIDADE[caso.prioridade]}</Etiqueta>
          <Etiqueta>{TIPO[caso.tipo]}</Etiqueta>
          <Etiqueta tom={caso.status === "publicado" ? "ok" : "neutro"}>{STATUS[caso.status]}</Etiqueta>
        </div>
        <div className="resumo-caso">
          <span className="letreiro-linha">{caso.linha}</span>
          <div className="resumo-texto">
            <h1>{caso.titulo}</h1>
            <p className="secundario">
              {caso.sentido ? `Sentido ${caso.sentido}. ` : ""}
              {caso.id_veiculo ? `Veículo ${caso.id_veiculo}. ` : ""}Detectado às {horaSeg(caso.detectado_em)}.
            </p>
          </div>
          {caso.stop_name && (
            <span className="placa pequena" aria-label={`Ponto ${caso.stop_name}`}>
              <span className="placa-in">
                <span className="tipo">Ponto</span>
                <span className="nome">{caso.stop_name}</span>
              </span>
            </span>
          )}
        </div>
        <div className="numeros">
          {caso.observado_min != null && (
            <div className={`numero${anormal ? " anormal" : ""}`}>
              <span>Intervalo agora</span>
              <b>{minutos(caso.observado_min)}</b>
            </div>
          )}
          {caso.planejado_min != null && (
            <div className="numero">
              <span>Planejado</span>
              <b>{minutos(caso.planejado_min)}</b>
            </div>
          )}
          {caso.normal_min != null && (
            <div className="numero">
              <span>Normal neste horário</span>
              <b>{minutos(caso.normal_min)}</b>
            </div>
          )}
          {caso.dossie?.pontos_afetados != null && (
            <div className="numero">
              <span>Pontos afetados</span>
              <b>{caso.dossie.pontos_afetados}</b>
            </div>
          )}
          {mapa && (
            <div className="numero">
              <span>Ônibus da linha agora</span>
              <b>{mapa.resumo_frota.total}</b>
            </div>
          )}
          {nivel ? (
            <div className="numero">
              <span>Confiança da revisão</span>
              <b>
                <span className={`nivel-conf ${nivel.nivel}`}>{nivel.rotulo}</span>
                <small className="terciario nivel-detalhe">{nivel.detalhe}</small>
              </b>
            </div>
          ) : (
            caso.confianca != null && (
              <div className="numero">
                <span>{caso.dossie ? "Confiança declarada pela IA" : "Força do sinal da regra"}</span>
                <b>{pct(caso.confianca)}</b>
              </div>
            )
          )}
          {caso.risco != null && (
            <div className={`numero${caso.risco >= 0.5 ? " anormal" : ""}`}>
              <span>Risco</span>
              <b>{caso.risco >= 0.5 ? "Alto" : "Baixo"}</b>
            </div>
          )}
        </div>
        {caso.motivo_humano && podeDecidir && (
          <p className="porque">
            <b>Por que este caso precisa de você: </b>
            {caso.motivo_humano}
          </p>
        )}
      </section>

      <MapaOperacao caso={caso} onDados={setMapa} />

      <div className="grade-detalhe">
        <div className="coluna">
          {caso.dossie && (
            <section className="cartao" aria-label="O que a IA encontrou">
              <div className="cartao-cab">
                <h2>O que a IA encontrou</h2>
                <span className="terciario">{caso.dossie.modelo}</span>
              </div>
              <div className="cartao-corpo">
                <p>{caso.dossie.hipotese}</p>
                <ul className="provas">
                  {caso.dossie.provas.map((p) => (
                    <li key={p.ref}>
                      {p.verificada ? <IconeOk /> : <IconeDuvida />}
                      <span>
                        {p.descricao}
                        <span className="dado origem">origem: {p.ref}</span>
                      </span>
                    </li>
                  ))}
                </ul>
                {caso.dossie.alternativas.length > 0 && (
                  <p className="secundario">Outra explicação considerada: {caso.dossie.alternativas.join("; ")}</p>
                )}
              </div>
            </section>
          )}

          {caso.parecer && (
            <section className={`cartao${caso.parecer.veredito !== "confirma" ? " contestou" : ""}`} aria-label="Revisão independente">
              <div className="cartao-cab">
                <h2>Revisão independente</h2>
                <span className="terciario">outro modelo de IA · {caso.parecer.modelo}</span>
              </div>
              <div className="cartao-corpo revisao">
                <div className="confianca">
                  {nivel ? (
                    <>
                      <b className={`nivel-conf ${nivel.nivel}`}>{nivel.rotulo}</b>
                      <span>{nivel.nivel === "sem" ? "1 revisão só" : `${nivel.detalhe} concordam`}</span>
                    </>
                  ) : (
                    <>
                      <b>{pct(caso.parecer.confianca)}</b>
                      <span>confiança</span>
                    </>
                  )}
                </div>
                <p>
                  <b>{VEREDITO[caso.parecer.veredito]}.</b> {caso.parecer.motivos}
                </p>
              </div>
              {caso.parecer.furo_encontrado && (
                <p className="furo">
                  <b>Furo encontrado:</b> {caso.parecer.furo_encontrado}
                </p>
              )}
            </section>
          )}
        </div>

        <div className="coluna">
          {podeDecidir && <FormDecisao caso={caso} onDecidido={onDecidido} />}
          {caso.decisao && (
            <section className="cartao">
              <div className="cartao-cab">
                <h2>Decisão registrada</h2>
              </div>
              <div className="cartao-corpo">
                <p>
                  {caso.decisao.operador}{" "}
                  {caso.decisao.decisao === "rejeitou" ? "rejeitou o alerta" : caso.decisao.decisao === "ajustou" ? "ajustou o aviso" : "aceitou a sugestão"} às{" "}
                  {horaSeg(caso.decisao.decidido_em)}.{caso.decisao.motivo ? ` Motivo: ${caso.decisao.motivo}.` : ""}
                </p>
                {caso.decisao.texto_final && caso.decisao.decisao !== "rejeitou" && <p className="aviso-sugerido">{caso.decisao.texto_final}</p>}
                {caso.status === "publicado" && (
                  <p className="sucesso">
                    O aviso já está no app do passageiro.{" "}
                    <Link href={`/passageiro?linha=${encodeURIComponent(caso.linha)}&ponto=${encodeURIComponent(caso.stop_id ?? "")}`}>
                      Ver como o passageiro vê
                    </Link>
                  </p>
                )}
              </div>
            </section>
          )}
          <Contexto mapa={mapa} />
        </div>
      </div>

      <FrotaDaLinha mapa={mapa} />
      <Historico passos={caso.passos} detector={caso.detector} />
    </div>
  );
}

function IconeOk() {
  return (
    <svg viewBox="0 0 20 20" aria-label="Prova verificada">
      <circle cx="10" cy="10" r="9" fill="var(--ok-suave)" />
      <path d="m6 10.2 2.6 2.6L14 7.4" fill="none" stroke="var(--ok)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
function IconeDuvida() {
  return (
    <svg viewBox="0 0 20 20" aria-label="Prova sem origem verificada">
      <circle cx="10" cy="10" r="9" fill="var(--media-suave)" />
      <path d="M10 5.5v5.5M10 13.8v.4" stroke="var(--media)" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}
