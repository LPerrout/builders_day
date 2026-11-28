// Sessão do operador: token assinado pelo backend, guardado no navegador até expirar.
export interface Sessao {
  token: string;
  usuario: string;
  nome: string;
  expira_em: number; // epoch em segundos
}

const CHAVE = "onda.sessao";

export function lerSessao(): Sessao | null {
  try {
    const s = JSON.parse(localStorage.getItem(CHAVE) ?? "null") as Sessao | null;
    if (!s || s.expira_em * 1000 < Date.now()) return null;
    return s;
  } catch {
    return null;
  }
}

export function guardarSessao(s: Sessao) {
  try {
    localStorage.setItem(CHAVE, JSON.stringify(s));
  } catch {
    /* sem armazenamento: a sessão dura só esta aba */
  }
}

export function encerrarSessao() {
  try {
    localStorage.removeItem(CHAVE);
  } catch {
    /* nada a fazer */
  }
}
