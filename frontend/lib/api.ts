import type {
  Aviso,
  CasoDetalhe,
  CasoResumo,
  DecisaoHumana,
  LinhaDemo,
  Metricas,
  Previsao,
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

async function req<T>(caminho: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`${API_URL}${caminho}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
      cache: "no-store",
    });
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
    throw new ErroApi(r.status, msg);
  }
  return r.json() as Promise<T>;
}

export const api = {
  relogio: () => req<Relogio>("/relogio"),
  casos: () => req<CasoResumo[]>("/casos"),
  caso: (id: string) => req<CasoDetalhe>(`/casos/${encodeURIComponent(id)}`),
  decidir: (id: string, decisao: DecisaoHumana, operador: string, texto_final?: string) =>
    req<CasoDetalhe>(`/casos/${encodeURIComponent(id)}/decisao`, {
      method: "POST",
      body: JSON.stringify({ decisao, operador, texto_final: texto_final || null }),
    }),
  metricas: () => req<Metricas>("/metricas"),
  linhas: () => req<LinhaDemo[]>("/linhas"),
  previsao: (linha: string, stop_id: string) =>
    req<Previsao>(`/previsao?linha=${encodeURIComponent(linha)}&stop_id=${encodeURIComponent(stop_id)}`),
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
  return () => es.close();
}
