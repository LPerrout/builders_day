"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Mapa } from "@/components/mapa/Mapa";
import { hora, minutosAte } from "@/lib/formato";
import type { PrevisaoVeiculo } from "@/lib/tipos";
import { AvisosOperacao } from "./AvisosOperacao";
import { Dotplot } from "./Dotplot";
import { usePassageiro } from "./usePassageiro";

const HORIZONTE_MIN = 30;

/** Tela 2: quando chega, em horário de relógio, com faixa de incerteza e avisos aprovados pela operação. */
export function Resultado({ linha, ponto, sentido }: { linha: string; ponto: string; sentido: string }) {
  const p = usePassageiro(linha, ponto);
  const [agora, setAgora] = useState(() => new Date());

  useEffect(() => {
    const t = setInterval(() => setAgora(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  // um ponto pode ser atendido nos dois sentidos: mostra só os ônibus que vão para onde a pessoa vai
  const proximos = (p.previsao?.veiculos ?? [])
    .filter((v) => !sentido || v.destino === sentido)
    .filter((v) => minutosAte(v.chegada_p50, agora) <= HORIZONTE_MIN);
  const [primeiro, ...resto] = proximos;
  // ônibus que chegam com menos de 1 min de diferença viram um cartão só ("chegando juntos")
  const seguintes: { v: PrevisaoVeiculo; juntos: number }[] = [];
  for (const v of resto) {
    const ultimo = seguintes[seguintes.length - 1];
    const base = ultimo?.v ?? primeiro;
    if (base && Math.abs(Date.parse(v.chegada_p50) - Date.parse(base.chegada_p50)) < 60000) {
      if (ultimo) ultimo.juntos += 1;
      else seguintes.push({ v, juntos: 1 });
    } else seguintes.push({ v, juntos: 1 });
  }
  const pontoInfo = p.detalheLinha?.pontos.find((x) => x.stop_id === ponto && (!sentido || x.sentido === sentido)) ?? p.pontoAtual;
  const segundosDesde = p.atualizadoEm ? Math.max(0, Math.round((agora.getTime() - p.atualizadoEm) / 1000)) : null;
  const ids = new Set(proximos.map((v) => v.id_veiculo));

  return (
    <div className="resultado">
      <div className="ponto-cab">
        <span className="placa" aria-label={`Ponto ${pontoInfo?.stop_name ?? ""}`}>
          <span className="placa-in">
            <span className="tipo">Ponto de ônibus</span>
            <span className="nome">{pontoInfo?.stop_name ?? p.previsao?.stop_name ?? "…"}</span>
            {(sentido || pontoInfo) && <span className="sentido">sentido {sentido || pontoInfo?.sentido}</span>}
          </span>
        </span>
        <span className="linha-destino">
          <span className="letreiro-linha">{linha}</span>
          {(sentido || pontoInfo) && <b>para {sentido || pontoInfo?.sentido}</b>}
        </span>
      </div>

      <AvisosOperacao avisos={p.avisos} />

      {p.carregando && !p.previsao ? (
        <div className="cartao esqueleto" aria-busy="true" aria-label="Carregando previsão">
          <span />
          <span />
          <span />
        </div>
      ) : primeiro ? (
        <>
          <Proximo v={primeiro} agora={agora} geradaEm={p.previsao!.agora} />
          {seguintes.slice(0, 2).map(({ v, juntos }) => (
            <Seguinte key={v.id_veiculo} v={v} agora={agora} juntos={juntos} />
          ))}
        </>
      ) : p.previsao ? (
        <div className="cartao vazio">Nenhum ônibus previsto nos próximos {HORIZONTE_MIN} min nesta linha.</div>
      ) : null}

      <p className="atualizado" aria-live="polite">
        {p.erro ? (
          <span className="erro">Não foi possível atualizar agora. Tentando de novo…</span>
        ) : segundosDesde != null ? (
          `Atualizado há ${segundosDesde} s`
        ) : (
          ""
        )}
      </p>

      {p.mapa && proximos.length > 0 && (
        <section className="cartao lavem" aria-label="Ônibus chegando no mapa">
          <Mapa
            tracados={[{ pontos: p.mapa.pontos, destaque: true, rotulo: `${linha} → ${p.mapa.destino}` }]}
            paradas={[]}
            veiculos={p.mapa.veiculos.filter((v) => ids.has(v.id_veiculo))}
            foco={p.mapa.ponto}
            rotuloFoco="Você está aqui"
            chaveVista={`${linha}-${ponto}`}
            altura={220}
            enquadrar="foco"
          />
        </section>
      )}

      <Link href="/passageiro" className="botao grande">
        Consultar outra linha
      </Link>
    </div>
  );
}

function Proximo({ v, agora, geradaEm }: { v: PrevisaoVeiculo; agora: Date; geradaEm: string }) {
  const min = Math.max(0, Math.round(minutosAte(v.chegada_p50, agora)));
  const decorrido = Math.max(0, -minutosAte(geradaEm, agora));
  const quantis = v.quantis_min.map((q) => Math.max(0, q - decorrido));
  const p90 = Math.max(1, Math.round(minutosAte(v.chegada_p90, agora)));
  const dentro = quantis.filter((q) => q <= p90).length;
  const maxMin = Math.max(15, Math.ceil(Math.max(...quantis) / 5) * 5);
  return (
    <article className="cartao proximo" aria-label={`Próximo ônibus chega ${hora(v.chegada_p10) === hora(v.chegada_p90) ? `às ${hora(v.chegada_p10)}` : `entre ${hora(v.chegada_p10)} e ${hora(v.chegada_p90)}`}`}>
      <span className="rotulo-proximo">Próximo ônibus</span>
      <p className="janela">
        <Janela v={v} />
      </p>
      <p className="em-cerca">{min <= 0 ? "chegando agora" : `em cerca de ${min} min`}</p>
      <Dotplot quantis={quantis} corte={p90} maxMin={maxMin} />
      <p className="legenda-dotplot">
        Cada ponto é uma chance: <b>{dentro} de 20</b> chegam até {hora(v.chegada_p90)}.
      </p>
    </article>
  );
}

function Seguinte({ v, agora, juntos }: { v: PrevisaoVeiculo; agora: Date; juntos: number }) {
  const min = Math.max(0, Math.round(minutosAte(v.chegada_p50, agora)));
  return (
    <div className="cartao seguinte">
      <span className="secundario">{juntos > 1 ? `${juntos} ônibus juntos` : "Depois"}</span>
      <span>
        <Janela v={v} curta />
      </span>
      <span className="terciario">~{min} min</span>
    </div>
  );
}

/** "Chega entre 14:06 e 14:09", ou "Chega às 14:06" quando a faixa cabe no mesmo minuto. */
function Janela({ v, curta = false }: { v: PrevisaoVeiculo; curta?: boolean }) {
  const de = hora(v.chegada_p10);
  const ate = hora(v.chegada_p90);
  if (de === ate)
    return (
      <>
        {curta ? "às " : "Chega às "}
        <b>{de}</b>
      </>
    );
  return (
    <>
      {curta ? "entre " : "Chega entre "}
      <b>{de}</b> e <b>{ate}</b>
    </>
  );
}
