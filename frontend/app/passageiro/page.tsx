"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Cabecalho } from "@/components/layout/Cabecalho";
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

/** App do passageiro: escolhe linha e ponto, vê quando o ônibus chega e os avisos aprovados. */
function AppDoPassageiro() {
  const params = useSearchParams();
  const p = usePassageiro(params.get("linha") ?? "", params.get("ponto") ?? "");
  const [agora, setAgora] = useState<Date | null>(null);

  // relógio local do cartão; a referência de tempo vem de `previsao.agora`
  useEffect(() => {
    if (!p.previsao) return;
    const base = { servidor: Date.parse(p.previsao.agora), local: Date.now() };
    setAgora(new Date(base.servidor));
    const t = setInterval(() => setAgora(new Date(base.servidor + Date.now() - base.local)), 1000);
    return () => clearInterval(t);
  }, [p.previsao]);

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
                  {l.linha}
                </option>
              ))}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="ponto">Ponto</label>
            <select id="ponto" value={p.ponto} onChange={(e) => p.setPonto(e.target.value)}>
              {p.linhaAtual?.pontos.map((pt) => (
                <option key={pt.stop_id} value={pt.stop_id}>
                  {pt.stop_name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {p.pontoAtual && (
          <div className="ponto-atual">
            <span className="nome">{p.pontoAtual.stop_name}</span>
            <span className="secundario">
              Linha {p.linhaAtual?.linha} · {p.linhaAtual?.nome} · sentido {p.pontoAtual.sentido}
            </span>
          </div>
        )}

        <AvisosOperacao avisos={p.avisos} />

        {p.previsao && agora && p.previsao.veiculos.map((v) => <CartaoChegada key={v.id_veiculo} veiculo={v} geradaEm={p.previsao!.agora} agora={agora} />)}

        {p.erro && <p className="erro">{p.erro}</p>}
        <p className="fonte-dados">Dados: SMTR, Prefeitura do Rio de Janeiro</p>
      </main>
    </>
  );
}
