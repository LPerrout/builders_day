"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, assinarEventos, ErroApi } from "@/lib/api";
import { lerSessao } from "@/lib/sessao";
import type { CasoDetalhe, CasoResumo, Cidade, EstadoFonte, Metricas } from "@/lib/tipos";

/** Estado da Central: fila, caso aberto, indicadores e cidade. Sem sessão válida, manda para o login. */
export function useCentral() {
  const router = useRouter();
  const [casos, setCasos] = useState<CasoResumo[]>([]);
  const [metricas, setMetricas] = useState<Metricas | null>(null);
  const [cidade, setCidade] = useState<Cidade | null>(null);
  const [selecionado, setSelecionado] = useState<string | null>(null);
  const [caso, setCaso] = useState<CasoDetalhe | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [autorizado, setAutorizado] = useState(false);
  const [sentinela, setSentinela] = useState<EstadoFonte | null>(null);
  const [som, setSomEstado] = useState(false);
  const vistos = useRef<Set<string> | null>(null); // casos de prioridade alta que já esperavam o operador

  useEffect(() => {
    try {
      setSomEstado(localStorage.getItem("onda.som") === "1");
    } catch {
      /* navegador sem armazenamento: som fica desligado */
    }
  }, []);
  const setSom = useCallback((ligado: boolean) => {
    setSomEstado(ligado);
    try {
      localStorage.setItem("onda.som", ligado ? "1" : "0");
    } catch {
      /* ignora */
    }
    if (ligado) tocarAlerta(); // confirma que o som funciona (e libera o áudio no navegador)
  }, []);

  // Alerta: título da aba com quantos casos esperam você; som quando chega caso NOVO de prioridade alta.
  useEffect(() => {
    const aguardando = casos.filter((c) => DECIDIVEIS.has(c.status));
    document.title = aguardando.length > 0 ? `(${aguardando.length}) onda · Central` : "onda · Central";
    const altos = new Set(aguardando.filter((c) => c.prioridade === "alta").map((c) => c.id));
    if (vistos.current && som && [...altos].some((id) => !vistos.current!.has(id))) tocarAlerta();
    vistos.current = altos;
  }, [casos, som]);

  const tratar = useCallback(
    (e: unknown, padrao: string) => {
      if (e instanceof ErroApi && e.status === 401) {
        router.replace("/entrar");
        return;
      }
      setErro(e instanceof ErroApi ? e.message : padrao);
    },
    [router],
  );

  const recarregar = useCallback(async () => {
    try {
      const [lista, m] = await Promise.all([api.casos(), api.metricas()]);
      setCasos(lista);
      setMetricas(m);
      setErro(null);
      setSelecionado((atual) => atual ?? lista[0]?.id ?? null);
    } catch (e) {
      tratar(e, "Não foi possível carregar a fila.");
    }
  }, [tratar]);

  useEffect(() => {
    if (!lerSessao()) {
      router.replace("/entrar");
      return;
    }
    setAutorizado(true);
    recarregar();
    const carregarCidade = () => {
      api.cidade().then(setCidade).catch(() => undefined);
      api
        .fontes()
        .then((fs) => setSentinela(fs.find((f) => f.id === "sentinela") ?? null))
        .catch(() => undefined);
    };
    carregarCidade();
    const t1 = setInterval(recarregar, 10000);
    const t2 = setInterval(carregarCidade, 30000);
    const parar = assinarEventos(() => recarregar());
    return () => {
      clearInterval(t1);
      clearInterval(t2);
      parar();
    };
  }, [recarregar, router]);

  useEffect(() => {
    if (!selecionado || !autorizado) return;
    let ativo = true;
    api
      .caso(selecionado)
      .then((c) => ativo && setCaso(c))
      .catch((e) => ativo && tratar(e, "Não foi possível abrir o caso."));
    return () => {
      ativo = false;
    };
  }, [selecionado, casos, autorizado, tratar]);

  return { autorizado, casos, metricas, cidade, sentinela, selecionado, setSelecionado, caso, erro, recarregar, som, setSom };
}

const DECIDIVEIS = new Set(["aguardando_operador", "contestado", "nao_verificado"]);

/** Dois bipes curtos (Web Audio, sem arquivo). Falha em silêncio se o navegador bloquear. */
function tocarAlerta() {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    [0, 0.22].forEach((atraso, i) => {
      const osc = ctx.createOscillator();
      const vol = ctx.createGain();
      osc.frequency.value = i === 0 ? 880 : 1175;
      vol.gain.setValueAtTime(0.0001, ctx.currentTime + atraso);
      vol.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + atraso + 0.02);
      vol.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + atraso + 0.18);
      osc.connect(vol).connect(ctx.destination);
      osc.start(ctx.currentTime + atraso);
      osc.stop(ctx.currentTime + atraso + 0.2);
    });
    setTimeout(() => ctx.close(), 800);
  } catch {
    /* sem áudio */
  }
}
