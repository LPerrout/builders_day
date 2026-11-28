"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Simbolo } from "@/components/ui/Simbolo";
import { api, ErroApi } from "@/lib/api";
import { guardarSessao, lerSessao } from "@/lib/sessao";

/** Entrada do operador da SMTR. O app do passageiro é aberto, sem login. */
export default function Entrar() {
  const router = useRouter();
  const [usuario, setUsuario] = useState("");
  const [senha, setSenha] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    if (lerSessao()) router.replace("/");
  }, [router]);

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    setEnviando(true);
    setErro(null);
    try {
      guardarSessao(await api.entrar(usuario, senha));
      router.replace("/");
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : "Não foi possível entrar agora.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <main className="tela-entrar">
      <form className="cartao caixa-entrar" onSubmit={enviar}>
        <div className="marca-entrar">
          <Simbolo />
          <span>onda</span>
        </div>
        <div>
          <h1>Central do operador</h1>
          <p className="secundario">Acesso restrito à equipe de monitoramento da SMTR.</p>
        </div>
        <div className="campo">
          <label htmlFor="usuario">Usuário</label>
          <input id="usuario" autoComplete="username" value={usuario} onChange={(e) => setUsuario(e.target.value)} required autoFocus />
        </div>
        <div className="campo">
          <label htmlFor="senha">Senha</label>
          <input id="senha" type="password" autoComplete="current-password" value={senha} onChange={(e) => setSenha(e.target.value)} required />
        </div>
        {erro && <p className="erro" role="alert">{erro}</p>}
        <button className="botao principal" type="submit" disabled={enviando}>
          {enviando ? "Entrando…" : "Entrar"}
        </button>
        <p className="terciario">
          É passageiro? <Link href="/passageiro">Veja quando seu ônibus chega</Link>, sem precisar de conta.
        </p>
      </form>
    </main>
  );
}
