"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Cabecalho } from "@/components/layout/Cabecalho";
import { Mapa } from "@/components/mapa/Mapa";
import { AvisosOperacao } from "@/components/passageiro/AvisosOperacao";
import { CartaoChegada } from "@/components/passageiro/CartaoChegada";
import { usePassageiro } from "@/components/passageiro/usePassageiro";

export default function PaginaPassageiro() {
  return (
    <Suspense fallback={null}>
      <AppDoPassageiro />
    </Suspense>
  );
}

/** App do passageiro (sem login): escolhe linha e ponto, vê o ônibus chegando no mapa e quando ele chega. */
function AppDoPassageiro() {
  const params = useSearchParams();
  const p = usePassageiro(params.get("linha") ?? "", params.get("ponto") ?? "");
  const [agora, setAgora] = useState<Date | null>(null);

  useEffect(() => {
    if (!p.previsao) return;
    const base = { servidor: Date.parse(p.previsao.agora), local: Date.now() };
    setAgora(new Date(base.servidor));
    const t = setInterval(() => setAgora(new Date(base.servidor + Date.now() - base.local)), 1000);
    return () => clearInterval(t);
  }, [p.previsao]);

  const aCaminho = p.previsao?.veiculos ?? [];
  const idsACaminho = new Set(aCaminho.map((v) => v.id_veiculo));

  return (
    <>
      <Cabecalho />
      <main className="passageiro">
        <h1>Quando meu ônibus chega?</h1>

        <div className="seletores">
          <div className="campo">
            <label htmlFor="linha">Linha</label>
            <select id="linha" value={p.linha} onChange={(e) => p.setLinha(e.target.value)}>
              {p.linhas.map((l) => (
                <option key={l.linha} value={l.linha}>
                  {l.linha} · {l.nome}
                </option>
              ))}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="ponto">Ponto</label>
            <select id="ponto" value={p.ponto} onChange={(e) => p.setPonto(e.target.value)} disabled={!p.detalheLinha}>
              {p.detalheLinha?.pontos.map((pt) => (
                <option key={`${pt.stop_id}-${pt.sentido}`} value={pt.stop_id}>
                  {pt.stop_name} (sentido {pt.sentido})
                </option>
              ))}
            </select>
          </div>
        </div>

        {p.pontoAtual && (
          <div className="ponto-atual">
            <span className="nome">{p.pontoAtual.stop_name}</span>
            <span className="secundario">
              Linha {p.linha} · sentido {p.pontoAtual.sentido}
            </span>
          </div>
        )}

        <AvisosOperacao avisos={p.avisos} />

        {p.mapa && (
          <section className="cartao lavem" aria-label="Ônibus chegando no mapa">
            <Mapa
              tracados={[{ pontos: p.mapa.pontos, destaque: true, rotulo: `${p.linha} → ${p.mapa.destino}` }]}
              paradas={[]}
              veiculos={p.mapa.veiculos.filter((v) => idsACaminho.has(v.id_veiculo))}
              foco={p.mapa.ponto}
              rotuloFoco="Você está aqui"
              chaveVista={`${p.linha}-${p.ponto}`}
              altura={260}
            />
            <p className="terciario">Setas azuis: ônibus da linha vindo para o seu ponto, posição real a cada 30 s.</p>
          </section>
        )}

        {agora && aCaminho.map((v) => <CartaoChegada key={v.id_veiculo} veiculo={v} geradaEm={p.previsao!.agora} agora={agora} />)}

        {!p.carregando && p.previsao && aCaminho.length === 0 && (
          <div className="cartao vazio">Nenhum ônibus desta linha a caminho deste ponto agora. Tente outro ponto ou volte em alguns minutos.</div>
        )}

        {p.erro && <p className="erro">{p.erro}</p>}
        <p className="fonte-dados">
          Previsão calculada com a posição real dos ônibus e o trajeto oficial da linha. Dados: SMTR, Prefeitura do Rio de Janeiro.
        </p>
      </main>
    </>
  );
}
