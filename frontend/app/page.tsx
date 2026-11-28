"use client";

import { useEffect, useState } from "react";
import { DetalheCaso } from "@/components/central/DetalheCaso";
import { Indicadores } from "@/components/central/Indicadores";
import { ListaCasos } from "@/components/central/ListaCasos";
import { useCentral } from "@/components/central/useCentral";
import { AbasOperador } from "@/components/layout/AbasOperador";
import { Cabecalho } from "@/components/layout/Cabecalho";

/** Central do operador (exige login): indicadores no topo, fila à esquerda, caso com mapa ao vivo à direita. */
export default function CentralDoOperador() {
  const { autorizado, casos, metricas, cidade, selecionado, setSelecionado, caso, erro, recarregar } = useCentral();
  const [aviso, setAviso] = useState<string | null>(null);
  useEffect(() => {
    if (!aviso) return;
    const t = setTimeout(() => setAviso(null), 6000);
    return () => clearTimeout(t);
  }, [aviso]);
  if (!autorizado) return null;

  return (
    <>
      <Cabecalho />
      <AbasOperador />
      {aviso && (
        <div className="toast" role="status">
          {aviso}
        </div>
      )}
      <main className="pagina">
        <Indicadores metricas={metricas} cidade={cidade} />
        <div className="area">
          <ListaCasos casos={casos} selecionado={selecionado} onSelecionar={setSelecionado} erro={erro} />
          {caso ? (
            <DetalheCaso
              caso={caso}
              onDecidido={(msg) => {
                setAviso(msg);
                recarregar();
              }}
            />
          ) : (
            <section className="cartao vazio">Escolha um caso na fila para ver os detalhes.</section>
          )}
        </div>
      </main>
    </>
  );
}
