"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Simbolo } from "@/components/ui/Simbolo";
import { horaSeg } from "@/lib/formato";
import { encerrarSessao, lerSessao } from "@/lib/sessao";
import { useRelogio } from "@/lib/useRelogio";

/** Cabeçalho comum: marca, troca de tela, relógio do sistema e, na Central, o operador logado. */
export function Cabecalho() {
  const caminho = usePathname();
  const router = useRouter();
  const { estado, agora } = useRelogio();
  const [operador, setOperador] = useState<string | null>(null);

  useEffect(() => setOperador(lerSessao()?.nome ?? null), [caminho]);

  const replay = estado?.modo === "replay";

  function sair() {
    encerrarSessao();
    router.replace("/entrar");
  }

  return (
    <>
      <header className="cabecalho">
        <Link href="/" className="marca" aria-label="onda, página inicial">
          <Simbolo cor="#FFFFFF" />
          <span>onda</span>
        </Link>
        <nav className="abas" aria-label="Telas">
          <Link href="/" aria-current={caminho !== "/passageiro" ? "page" : undefined}>
            Central do operador
          </Link>
          <Link href="/passageiro" aria-current={caminho === "/passageiro" ? "page" : undefined}>
            App do passageiro
          </Link>
        </nav>
        <div className="relogio">
          {estado && (
            <span className={`selo-modo ${replay ? "replay" : "vivo"}`} title={replay ? `Horário simulado: ${estado.janela_replay ?? "dados gravados"}` : "Dados em tempo real"}>
              {replay ? "REPLAY" : "AO VIVO"}
            </span>
          )}
          {replay && <span className="janela-replay">{estado?.janela_replay}</span>}
          <span className="hora" aria-label="Horário do sistema, hora do Rio">
            {agora ? horaSeg(agora) : "--:--:--"}
          </span>
          {operador && caminho !== "/passageiro" && (
            <span className="operador">
              {operador}
              <button className="botao-link" onClick={sair}>
                Sair
              </button>
            </span>
          )}
        </div>
      </header>
      {estado?.dados_de_exemplo && caminho !== "/passageiro" && (
        <div className="faixa-exemplo" role="note">
          Os casos da fila são de exemplo (a detecção e os agentes estão sendo ligados). Mapa, ônibus, chuva e previsão são dados reais, ao vivo.
        </div>
      )}
    </>
  );
}
