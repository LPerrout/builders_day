"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ErroApi } from "@/lib/api";

const ABAS = [
  { href: "/", rotulo: "Fila de casos" },
  { href: "/registro", rotulo: "Registro de decisões" },
  { href: "/metricas", rotulo: "Métricas" },
];

// A aba Planejamento só aparece quando o backend tem o Planejador ligado (PLANEJADOR_ATIVO=true).
// Pergunta uma vez por carregamento da página; 404 = desligado.
let planejadorLigado: Promise<boolean> | null = null;
function perguntarPlanejador(): Promise<boolean> {
  planejadorLigado ??= api
    .planejamento()
    .then(() => true)
    .catch((e) => {
      if (!(e instanceof ErroApi) || e.status !== 404) planejadorLigado = null; // erro passageiro: tenta de novo
      return false;
    });
  return planejadorLigado;
}

/** Navegação interna da Central do operador. */
export function AbasOperador() {
  const caminho = usePathname();
  const [comPlanejador, setComPlanejador] = useState(caminho === "/planejamento");

  useEffect(() => {
    let vivo = true;
    perguntarPlanejador().then((ok) => {
      if (vivo && ok) setComPlanejador(true);
    });
    return () => {
      vivo = false;
    };
  }, []);

  const abas = comPlanejador ? [...ABAS, { href: "/planejamento", rotulo: "Planejamento" }] : ABAS;
  return (
    <nav className="abas-operador" aria-label="Seções da Central">
      {abas.map((a) => (
        <Link key={a.href} href={a.href} aria-current={caminho === a.href ? "page" : undefined}>
          {a.rotulo}
        </Link>
      ))}
    </nav>
  );
}
