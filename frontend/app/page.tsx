"use client";

import { DetalheCaso } from "@/components/central/DetalheCaso";
import { Indicadores } from "@/components/central/Indicadores";
import { ListaCasos } from "@/components/central/ListaCasos";
import { useCentral } from "@/components/central/useCentral";
import { Cabecalho } from "@/components/layout/Cabecalho";

/** Central do operador: indicadores no topo, fila à esquerda, caso aberto à direita. */
export default function CentralDoOperador() {
  const { casos, metricas, selecionado, setSelecionado, caso, erro, recarregar } = useCentral();

  return (
    <>
      <Cabecalho />
      <main className="pagina">
        <Indicadores metricas={metricas} />
        <div className="area">
          <ListaCasos casos={casos} selecionado={selecionado} onSelecionar={setSelecionado} erro={erro} />
          {caso ? (
            <DetalheCaso caso={caso} onDecidido={recarregar} />
          ) : (
            <section className="cartao vazio">Escolha um caso na fila para ver os detalhes.</section>
          )}
        </div>
      </main>
    </>
  );
}
