"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Relogio } from "./tipos";

/** Relógio do sistema (real ou simulado), sincronizado com o backend a cada 15 s. */
export function useRelogio() {
  const [estado, setEstado] = useState<Relogio | null>(null);
  const [agora, setAgora] = useState<Date | null>(null);
  const base = useRef<{ servidor: number; local: number; vel: number } | null>(null);

  useEffect(() => {
    let vivo = true;
    const sincroniza = async () => {
      try {
        const r = await api.relogio();
        if (!vivo) return;
        base.current = { servidor: new Date(r.agora).getTime(), local: Date.now(), vel: r.velocidade || 1 };
        setEstado(r);
      } catch {
        /* mantém o último estado; a tela segue contando */
      }
    };
    sincroniza();
    const s = setInterval(sincroniza, 15000);
    const t = setInterval(() => {
      const b = base.current;
      if (b) setAgora(new Date(b.servidor + (Date.now() - b.local) * b.vel));
    }, 1000);
    return () => {
      vivo = false;
      clearInterval(s);
      clearInterval(t);
    };
  }, []);

  return { estado, agora };
}
