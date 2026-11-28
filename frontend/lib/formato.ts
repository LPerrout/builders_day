// Formatação de horários e números. Tudo é exibido na hora do Rio.
const FUSO = "America/Sao_Paulo";

const fmtHora = new Intl.DateTimeFormat("pt-BR", { timeZone: FUSO, hour: "2-digit", minute: "2-digit" });
const fmtHoraSeg = new Intl.DateTimeFormat("pt-BR", { timeZone: FUSO, hour: "2-digit", minute: "2-digit", second: "2-digit" });

export const hora = (iso: string | Date) => fmtHora.format(new Date(iso));
const fmtDia = new Intl.DateTimeFormat("pt-BR", { timeZone: FUSO, day: "2-digit", month: "2-digit" });
/** "28/11 · 10:43": data sempre junto da hora (o jurado precisa saber de que dia é o dado). */
export const dataHora = (iso: string | Date) => `${fmtDia.format(new Date(iso))} · ${fmtHora.format(new Date(iso))}`;
export const dataHoraSeg = (iso: string | Date) => `${fmtDia.format(new Date(iso))} às ${fmtHoraSeg.format(new Date(iso))}`;
export const horaSeg = (iso: string | Date) => fmtHoraSeg.format(new Date(iso));
export const pct = (n: number) => `${Math.round(n * 100)}%`;
export const minutos = (n: number) => `${n.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} min`;

export function minutosAte(iso: string, agora: Date): number {
  return (new Date(iso).getTime() - agora.getTime()) / 60000;
}
