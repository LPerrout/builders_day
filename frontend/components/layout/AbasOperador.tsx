"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ABAS = [
  { href: "/", rotulo: "Fila de casos" },
  { href: "/registro", rotulo: "Registro de decisões" },
  { href: "/metricas", rotulo: "Métricas" },
  { href: "/benchmark", rotulo: "Benchmark da previsão" },
];

/** Navegação interna da Central do operador. */
export function AbasOperador() {
  const caminho = usePathname();
  return (
    <nav className="abas-operador" aria-label="Seções da Central">
      {ABAS.map((a) => (
        <Link key={a.href} href={a.href} aria-current={caminho === a.href ? "page" : undefined}>
          {a.rotulo}
        </Link>
      ))}
    </nav>
  );
}
