import { encerrarSessao, lerSessao, type Sessao } from "./sessao";
import type {
  Aviso,
  CasoDetalhe,
  CasoResumo,
  Cidade,
  DecisaoHumana,
  EstadoFonte,
  LinhaDemo,
  MapaLinha,
  MapaPonto,
  Metricas,
  PainelMetricas,
  Planejamento,
  DiagnosticoLinha,
  NivelAviso,
  Previsao,
  RegistroDecisao,
  Relogio,
} from "./tipos";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ErroApi extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function req<T>(caminho: string, init?: RequestInit & { autenticado?: boolean }): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (init?.autenticado) {
    const s = lerSessao();
    if (!s) throw new ErroApi(401, "Entre com seu usuário de operador.");
    headers.Authorization = `Bearer ${s.token}`;
  }
  let r: Response;
  try {
    r = await fetch(`${API_URL}${caminho}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ErroApi(0, "Sem conexão com a central. Tentando de novo em instantes.");
  }
  if (!r.ok) {
    let msg = `Erro ${r.status}`;
    try {
      const corpo = await r.json();
      if (typeof corpo?.detail === "string") msg = corpo.detail;
    } catch {
      /* corpo sem JSON */
    }
    if (r.status === 401 && init?.autenticado) encerrarSessao();
    throw new ErroApi(r.status, msg);
  }
  return r.json() as Promise<T>;
}

const op = { autenticado: true } as const;

export const api = {
  // sessão
  entrar: (usuario: string, senha: string) =>
    req<Sessao>("/auth/entrar", { method: "POST", body: JSON.stringify({ usuario, senha }) }),

  // sistema
  relogio: () => req<Relogio>("/relogio"),
  fontes: () => req<EstadoFonte[]>("/fontes"),

  // operador (exige login)
  casos: () => req<CasoResumo[]>("/casos", op),
  caso: (id: string) => req<CasoDetalhe>(`/casos/${encodeURIComponent(id)}`, op),
  decidir: (id: string, decisao: DecisaoHumana, extra: { texto_final?: string; nivel?: NivelAviso; motivo?: string } = {}) =>
    req<CasoDetalhe>(`/casos/${encodeURIComponent(id)}/decisao`, {
      ...op,
      method: "POST",
      body: JSON.stringify({ decisao, texto_final: extra.texto_final || null, nivel: extra.nivel ?? null, motivo: extra.motivo || null }),
    }),
  decisoes: () => req<RegistroDecisao[]>("/decisoes", op),
  metricas: () => req<Metricas>("/metricas", op),
  painel: (horas = 6) => req<PainelMetricas>(`/metricas/painel?horas=${horas}`, op),
  cidade: () => req<Cidade>("/cidade", op),
  planejamento: () => req<Planejamento>("/planejamento", op),
  decidirPlanejamento: (linha: string, sentido: string, decisao: "aceitar" | "descartar", motivo?: string) =>
    req<DiagnosticoLinha>(`/planejamento/${encodeURIComponent(linha)}/${encodeURIComponent(sentido || "-")}/decisao`, {
      ...op,
      method: "POST",
      body: JSON.stringify({ decisao, motivo: motivo || null }),
    }),
  mapaLinha: (linha: string, stop_id?: string | null) =>
    req<MapaLinha>(`/linhas/${encodeURIComponent(linha)}/mapa${stop_id ? `?stop_id=${encodeURIComponent(stop_id)}` : ""}`, op),

  // passageiro (público)
  linhas: () => req<LinhaDemo[]>("/linhas"),
  linha: (linha: string) => req<LinhaDemo>(`/linhas/${encodeURIComponent(linha)}`),
  previsao: (linha: string, stop_id: string) =>
    req<Previsao>(`/previsao?linha=${encodeURIComponent(linha)}&stop_id=${encodeURIComponent(stop_id)}`),
  mapaPonto: (linha: string, stop_id: string) =>
    req<MapaPonto>(`/ponto/mapa?linha=${encodeURIComponent(linha)}&stop_id=${encodeURIComponent(stop_id)}`),
  avisos: (linha?: string, stop_id?: string) => {
    const q = new URLSearchParams();
    if (linha) q.set("linha", linha);
    if (stop_id) q.set("stop_id", stop_id);
    return req<Aviso[]>(`/avisos?${q.toString()}`);
  },
};

/** Assina o canal SSE. Devolve a função para cancelar. */
export function assinarEventos(onEvento: (tipo: string, dados: unknown) => void): () => void {
  if (typeof window === "undefined" || !("EventSource" in window)) return () => {};
  const es = new EventSource(`${API_URL}/stream`);
  const repassa = (tipo: string) => (e: MessageEvent) => {
    try {
      onEvento(tipo, JSON.parse(e.data));
    } catch {
      onEvento(tipo, null);
    }
  };
  es.addEventListener("caso", repassa("caso"));
  es.addEventListener("aviso", repassa("aviso"));
  es.addEventListener("planejamento", repassa("planejamento"));
  return () => es.close();
}
