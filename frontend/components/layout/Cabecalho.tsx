"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Simbolo } from "@/components/ui/Simbolo";
import { horaSeg } from "@/lib/formato";
import { useRelogio } from "@/lib/useRelogio";

/** Cabeçalho comum: marca, troca de tela e o relógio do sistema (real ou simulado). */
export function Cabecalho() {
  const caminho = usePathname();
  const { estado, agora } = useRelogio();

  const modo = !estado ? "Conectando…" : estado.modo === "replay" ? `Simulação · ${estado.janela_replay ?? "dados gravados"}` : "Ao vivo";

  return (
    <>
      <header className="cabecalho">
        <Link href="/" className="marca" aria-label="onda, página inicial">
          <Simbolo />
          <span>onda</span>
        </Link>
        <nav className="abas" aria-label="Telas">
          <Link href="/" aria-current={caminho === "/" ? "page" : undefined}>
            Central do operador
          </Link>
          <Link href="/passageiro" aria-current={caminho === "/passageiro" ? "page" : undefined}>
            App do passageiro
          </Link>
        </nav>
        <div className="relogio">
          <span className="modo" title={estado?.modo === "replay" ? "Horário simulado sobre dados gravados" : "Horário real"}>
            {modo}
          </span>
          <span className="hora" aria-label="Horário do sistema, hora do Rio">
            {agora ? horaSeg(agora) : "--:--:--"}
          </span>
        </div>
      </header>
      {estado?.dados_de_exemplo && (
        <div className="faixa-exemplo" role="note">
          Dados de exemplo: os casos e previsões abaixo são fictícios, para demonstrar as telas enquanto o núcleo é ligado.
        </div>
      )}
    </>
  );
}
