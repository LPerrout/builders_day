// Formatação de horários e números. Tudo é exibido na hora do Rio.
const FUSO = "America/Sao_Paulo";

const fmtHora = new Intl.DateTimeFormat("pt-BR", { timeZone: FUSO, hour: "2-digit", minute: "2-digit" });
const fmtHoraSeg = new Intl.DateTimeFormat("pt-BR", { timeZone: FUSO, hour: "2-digit", minute: "2-digit", second: "2-digit" });

export const hora = (iso: string | Date) => fmtHora.format(new Date(iso));
export const horaSeg = (iso: string | Date) => fmtHoraSeg.format(new Date(iso));
export const pct = (n: number) => `${Math.round(n * 100)}%`;

// Confiança da revisão independente: é contagem de votos (discreta), então vira nível, não porcentagem.
export type NivelConfianca = "alta" | "media" | "baixa" | "sem";
export function nivelConfianca(
  a: number | null | undefined,
  t: number | null | undefined,
): { nivel: NivelConfianca; rotulo: string; detalhe: string } | null {
  if (!t) return null;
  if (t <= 1) return { nivel: "sem", rotulo: "Sem medida", detalhe: "1 revisão só" };
  const n = a ?? 0;
  const f = n / t;
  const nivel: NivelConfianca = f >= 1 ? "alta" : f > 0.5 ? "media" : "baixa";
  const rotulo = { alta: "Alta", media: "Média", baixa: "Baixa", sem: "Sem medida" }[nivel];
  return { nivel, rotulo, detalhe: `${n} de ${t} revisões` };
}

export const minutos =(n: number) => `${n.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} min`;

export function minutosAte(iso: string, agora: Date): number {
  return (new Date(iso).getTime() - agora.getTime()) / 60000;
}
