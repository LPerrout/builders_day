// Todos os rótulos da interface em um lugar, em português simples (sem jargão interno).
import type { Prioridade, StatusCaso, TipoEvento, Veredito } from "./tipos";

export const TIPO: Record<TipoEvento, string> = {
  buraco: "Intervalo longo",
  comboio: "Ônibus colados",
  desvio: "Fora do trajeto",
  atraso: "Atraso",
  viagem_nao_saiu: "Viagem não saiu",
  excesso_velocidade: "Excesso de velocidade",
};

export const PRIORIDADE: Record<Prioridade, string> = {
  alta: "Prioridade alta",
  media: "Prioridade média",
  baixa: "Prioridade baixa",
  normal: "Sem prioridade",
};

export const STATUS: Record<StatusCaso, string> = {
  novo: "Detectado",
  investigando: "Em investigação",
  em_revisao: "Crítico revisando",
  contestado: "Contestado",
  aguardando_operador: "Aguardando você",
  publicado: "Aprovado e publicado",
  arquivado: "Arquivado sem aviso",
  rejeitado: "Rejeitado",
  nao_verificado: "Prova não verificada",
};

export const STATUS_IA_TRABALHANDO = new Set<StatusCaso>(["novo", "investigando", "em_revisao"]);
export const STATUS_DECIDIVEL = new Set<StatusCaso>(["aguardando_operador", "contestado", "nao_verificado"]);

export const VEREDITO: Record<Veredito, string> = {
  confirma: "Confirmou o problema",
  enfraquece: "Achou a evidência fraca",
  derruba: "Concluiu que é falso alarme",
  pede_mais_prova: "Pediu mais provas",
};

/** Quem fez cada passo do histórico, em linguagem de operador. */
export const ETAPA: Record<string, string> = {
  sentinela: "Detecção automática",
  investigador: "Investigação (IA)",
  recibos: "Checagem das provas",
  critico: "Revisão (outra IA)",
  politica: "Regra de encaminhamento",
  operador: "Operador",
  aprendiz: "Aprendizado",
  sistema: "Sistema",
};
