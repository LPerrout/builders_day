"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ErroApi } from "./api";
import { lerSessao } from "./sessao";

/** Telas do operador: sem sessão válida, vai para o login. Devolve `pronto` e um tratador de erro 401. */
export function useSessaoObrigatoria() {
  const router = useRouter();
  const [pronto, setPronto] = useState(false);
  useEffect(() => {
    if (!lerSessao()) router.replace("/entrar");
    else setPronto(true);
  }, [router]);
  const se401 = (e: unknown) => {
    if (e instanceof ErroApi && e.status === 401) router.replace("/entrar");
  };
  return { pronto, se401 };
}
