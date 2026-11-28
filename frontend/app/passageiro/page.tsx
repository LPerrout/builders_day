"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Cabecalho } from "@/components/layout/Cabecalho";
import { Consulta } from "@/components/passageiro/Consulta";
import { Resultado } from "@/components/passageiro/Resultado";

export default function PaginaPassageiro() {
  return (
    <Suspense fallback={null}>
      <AppDoPassageiro />
    </Suspense>
  );
}

/** App do passageiro (sem login): tela 1 escolhe linha, sentido e ponto; tela 2 mostra quando chega. */
function AppDoPassageiro() {
  const params = useSearchParams();
  const linha = params.get("linha") ?? "";
  const ponto = params.get("ponto") ?? "";
  const sentido = params.get("sentido") ?? "";
  return (
    <>
      <Cabecalho />
      <main className="passageiro">
        {linha && ponto ? <Resultado linha={linha} ponto={ponto} sentido={sentido} /> : <Consulta linhaInicial={linha} />}
        <p className="fonte-dados">Previsão calculada com a posição real dos ônibus e o trajeto oficial da linha. Dados: SMTR, Prefeitura do Rio de Janeiro.</p>
      </main>
    </>
  );
}
