// Espelho de backend/app/dominio/modelos.py (o contrato). Mudou lá, mude aqui.

export type ModoRelogio = "ao_vivo" | "replay";
export type TipoEvento = "buraco" | "comboio" | "desvio" | "atraso" | "viagem_nao_saiu" | "excesso_velocidade";
export type Prioridade = "alta" | "media" | "baixa" | "normal";
export type StatusCaso =
  | "novo"
  | "investigando"
  | "em_revisao"
  | "contestado"
  | "aguardando_operador"
  | "publicado"
  | "arquivado"
  | "rejeitado"
  | "nao_verificado";
export type Veredito = "confirma" | "enfraquece" | "derruba" | "pede_mais_prova";
export type NivelAviso = "nenhum" | "generico" | "ativo";
export type DecisaoHumana = "aceitou" | "rejeitou" | "ajustou";

export interface Relogio {
  agora: string;
  modo: ModoRelogio;
  velocidade: number;
  janela_replay: string | null;
  dados_de_exemplo: boolean;
}

export interface PrevisaoVeiculo {
  id_veiculo: string;
  linha: string;
  destino: string;
  stop_id: string;
  chegada_p50: string;
  chegada_p10: string;
  chegada_p90: string;
  quantis_min: number[];
}

export interface Previsao {
  agora: string;
  linha: string;
  stop_id: string;
  stop_name: string;
  veiculos: PrevisaoVeiculo[];
}

export interface Ponto {
  stop_id: string;
  stop_name: string;
  sentido: string;
  lat: number | null;
  lon: number | null;
}

export interface LinhaDemo {
  linha: string;
  nome: string;
  pontos: Ponto[];
}

export interface Prova {
  descricao: string;
  ref: string;
  verificada: boolean;
}

export interface Dossie {
  hipotese: string;
  provas: Prova[];
  alternativas: string[];
  passageiros_afetados_estimados: number | null;
  pontos_afetados: number | null;
  lacunas: string[];
  texto_sugerido: string | null;
  nivel_sugerido: NivelAviso;
  modelo: string;
}

export interface Parecer {
  veredito: Veredito;
  confianca: number; // medida: votos do veredito / revisões pedidas
  votos_a_favor?: number | null;
  votos_total?: number | null;
  confianca_declarada?: number | null; // o que o modelo escreveu; só auditoria
  motivos: string;
  furo_encontrado: string | null;
  modelo: string;
  avaliado_em: string | null;
}

export interface PassoAgente {
  em: string;
  agente: string;
  acao: string;
  resumo: string;
  ms: number | null;
  tokens: number | null;
  custo_usd: number | null;
}

export interface CasoResumo {
  id: string;
  chave: string;
  tipo: TipoEvento;
  prioridade: Prioridade;
  status: StatusCaso;
  etapa_atual: string | null;
  linha: string;
  sentido: string | null;
  stop_id: string | null;
  stop_name: string | null;
  id_veiculo: string | null;
  titulo: string;
  detectado_em: string;
  atualizado_em: string;
  confianca: number | null;
  votos_a_favor?: number | null;
  votos_total?: number | null;
  risco: number | null;
  progresso: string[];
}

export interface Decisao {
  decisao: DecisaoHumana;
  operador: string;
  decidido_em: string;
  texto_final: string | null;
  nivel: NivelAviso | null;
  motivo: string | null;
}

export interface RegistroDecisao {
  id_caso: string;
  linha: string;
  tipo: TipoEvento;
  titulo: string;
  sugestao_ia: NivelAviso;
  texto_sugerido: string | null;
  confianca_ia: number | null;
  decisao: DecisaoHumana;
  texto_final: string | null;
  motivo: string | null;
  operador: string;
  decidido_em: string;
  modelo_investigador: string | null;
  modelo_triagem: string | null;
}

export interface CasoDetalhe extends CasoResumo {
  descricao: string;
  evidencia_regra: string;
  confianca_regra: number;
  detector: string;
  planejado_min: number | null;
  normal_min: number | null;
  observado_min: number | null;
  motivo_humano: string | null;
  dossie: Dossie | null;
  parecer: Parecer | null;
  passos: PassoAgente[];
  decisao: Decisao | null;
}

export interface Aviso {
  id_caso: string;
  linha: string;
  stop_ids: string[];
  texto: string;
  nivel: NivelAviso;
  publicado_em: string;
  aprovado_por: string;
}

export interface Metricas {
  casos_abertos: number;
  casos_para_operador_ultima_hora: number;
  meta_casos_por_hora: number;
  decisoes_total: number;
  concordancia_ia_operador: number | null;
  meta_concordancia: number;
  previsao_dentro_2min: number | null;
  previsao_amostras: number;
  aguardando_operador: number;
  casos_hoje_por_tipo: Record<string, number>;
  tempo_medio_etapa_ms: Record<string, number>;
}

// ---------------------------------------------------------------- dados ao vivo (mapa, cidade, fontes)

export type Situacao = "movimento" | "parado" | "ponto_final" | "indefinido";

/** Qual fonte de posições está ativa e quanto da frota ela cobre. */
export interface ResumoFontePosicoes {
  fonte_posicoes: "its" | "gtfs_rt" | null;
  fonte_posicoes_nome: string;
  veiculos_no_ultimo_ciclo: number;
  referencia_frota_por_minuto: number;
  cobertura_estimada: number | null;
}

export interface VeiculoAoVivo {
  id_veiculo: string;
  lat: number;
  lon: number;
  rumo: number | null;
  velocidade_kmh: number | null;
  idade_s: number;
  destino: string | null;
  shape_id: string | null;
  situacao: Situacao;
  situacao_texto: string;
}

export interface ParadaMapa {
  stop_id: string;
  nome: string;
  lat: number;
  lon: number;
}

export interface TracadoMapa {
  shape_id: string;
  destino: string;
  direction_id: string;
  cor: string;
  pontos: [number, number][];
  paradas: ParadaMapa[];
}

export interface EstacaoChuva {
  nome: string;
  lat: number;
  lon: number;
  mm_15min: number | null;
  mm_1h: number | null;
  mm_24h: number | null;
  intensidade: string;
  medido_em: string | null;
  distancia_km?: number;
}

export interface MapaLinha extends ResumoFontePosicoes {
  linha: string;
  nome_linha: string;
  ponto_referencia: ParadaMapa;
  tracados: TracadoMapa[];
  veiculos: VeiculoAoVivo[];
  resumo_frota: { total: number; movimento: number; parado: number; ponto_final: number; indefinido: number };
  chuva_proxima: EstacaoChuva[];
}

export interface MapaPonto {
  ponto: ParadaMapa;
  destino: string;
  pontos: [number, number][];
  veiculos: VeiculoAoVivo[];
}

export interface Cidade extends ResumoFontePosicoes {
  onibus_ao_vivo: number;
  chuva_medida_em: string | null;
  estacoes_total: number;
  estacoes_com_chuva: number;
  maior_chuva: EstacaoChuva | null;
}

export interface EstadoFonte {
  id: string;
  nome: string;
  url: string;
  disponivel: boolean;
  ultimo_ok: string | null;
  ultima_falha: string | null;
  detalhe: string;
}

/** Foto da operação (uma por minuto): o mesmo formato vai para o Postgres e para a tela de métricas. */
export interface FotoMetricas {
  em: string;
  casos_abertos: number;
  aguardando_operador: number;
  casos_para_operador_ultima_hora: number;
  decisoes_total: number;
  concordancia_ia_operador: number | null;
  aceitas_sem_ajuste: number | null;
  regras_ativas: number;
  casos_detectados: number;
  casos_investigados: number;
  publicados_sozinhos: number;
  custo_ia_usd: number;
  onibus_ao_vivo?: number | null;
  passagens?: number;
}

export interface PainelMetricas {
  agora: string;
  atual: FotoMetricas;
  metricas: Metricas;
  historico: FotoMetricas[];
  status: Record<string, number>;
  funil: Record<string, number>;
  por_operador: { operador: string; decisoes: number; aceitou: number; ajustou: number; rejeitou: number; concordancia: number | null; mediana_ate_decisao_min: number | null }[];
  por_agente: { agente: string; passos: number; tokens: number; custo_usd: number; ms_medio: number | null }[];
  linhas: { linha: string; casos: number; publicados: number; tipos: Record<string, number> }[];
  rejeicoes_recentes: { caso: string; linha: string; motivo: string | null; operador: string }[];
  banco: { ligado: boolean; ok: boolean; erro: string | null; gravacoes: number };
}

// ---------------------------------------------------------------- Planejador (backend/app/dominio/planejamento.py)

export type ClassePlanejamento = "reforco" | "regulacao" | "excesso_oferta" | "ok" | "dados_insuficientes";
export type StatusSugestao = "pendente" | "aceita" | "descartada";

export interface DecisaoPlanejamento {
  decisao: StatusSugestao;
  operador: string;
  decidido_em: string;
  motivo: string | null;
  classe: ClassePlanejamento;
  sugestao: string;
}

export interface DiagnosticoLinha {
  linha: string;
  sentido: string;
  classe: ClassePlanejamento;
  sugestao: string | null;
  motivo_sem_sugestao: string | null;
  encaminhar_para: string | null;
  indicadores: {
    casos_hoje: Record<string, number>;
    intervalo_real_mediano_min: number | null;
    intervalo_real_medio_min: number | null;
    intervalo_programado_min: number | null;
    razao_intervalo: number | null;
    razao_ultima_hora: number | null;
    veiculos_ativos: number;
  };
  base: { minutos_observados: number; n_passagens: number; n_intervalos: number; texto: string };
  status: StatusSugestao;
  decisao: DecisaoPlanejamento | null;
  casos_exemplo: string[];
}

export interface Planejamento {
  gerado_em: string;
  dia: string;
  minutos_observados: number;
  n_passagens: number;
  base_texto: string;
  aviso: string;
  ressalvas: string[];
  linhas: DiagnosticoLinha[];
}
