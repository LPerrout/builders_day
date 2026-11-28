import type { Prioridade } from "@/lib/tipos";

type Tom = Prioridade | "ok" | "ia" | "neutro";

/** Etiqueta de status. A cor reforça, o texto informa (nunca só cor). */
export function Etiqueta({ tom = "neutro", children }: { tom?: Tom; children: React.ReactNode }) {
  const classe = tom === "normal" || tom === "neutro" ? "etiqueta" : `etiqueta ${tom}`;
  return (
    <span className={classe}>
      {tom === "alta" && <IconeAlerta />}
      {children}
    </span>
  );
}

function IconeAlerta() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true">
      <path d="M8 1.5 15 14H1z" fill="currentColor" />
      <path d="M8 6v3.5M8 11.3v.2" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}
