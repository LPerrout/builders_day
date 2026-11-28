"use client";

import { useMemo, useState } from "react";
import { Etiqueta } from "@/components/ui/Etiqueta";
import { dataHora, pct } from "@/lib/formato";
import { STATUS, STATUS_DECIDIVEL, STATUS_IA_TRABALHANDO, TIPO } from "@/lib/textos";
import type { CasoResumo, EstadoFonte, TipoEvento } from "@/lib/tipos";

type Filtro = "aguardando" | "ia" | "encerrados" | "todos";

const FILTROS: { id: Filtro; rotulo: string; casa: (c: CasoResumo) => boolean }[] = [
  { id: "aguardando", rotulo: "Aguardando você", casa: (c) => STATUS_DECIDIVEL.has(c.status) },
  { id: "ia", rotulo: "Em análise", casa: (c) => STATUS_IA_TRABALHANDO.has(c.status) },
  { id: "encerrados", rotulo: "Encerrados", casa: (c) => !STATUS_DECIDIVEL.has(c.status) && !STATUS_IA_TRABALHANDO.has(c.status) },
  { id: "todos", rotulo: "Todos", casa: () => true },
];

/** Fila de casos: filtro por status (padrão: os que esperam você), por tipo e por linha; risco alto primeiro. */
export function ListaCasos({
  casos,
  selecionado,
  onSelecionar,
  erro,
  sentinela,
  som = false,
  onSom,
}: {
  casos: CasoResumo[];
  selecionado: string | null;
  onSelecionar: (id: string) => void;
  erro: string | null;
  sentinela: EstadoFonte | null;
  som?: boolean;
  onSom?: (ligado: boolean) => void;
}) {
  const [filtro, setFiltro] = useState<Filtro>("aguardando");
  const [agrupar, setAgrupar] = useState(false);
  const [tipo, setTipo] = useState<TipoEvento | "">("");
  const [linha, setLinha] = useState("");

  const contagem = useMemo(() => Object.fromEntries(FILTROS.map((f) => [f.id, casos.filter(f.casa).length])) as Record<Filtro, number>, [casos]);
  const tipos = useMemo(() => [...new Set(casos.map((c) => c.tipo))], [casos]);
  const linhas = useMemo(() => [...new Set(casos.map((c) => c.linha))].sort(), [casos]);

  const visiveis = useMemo(() => {
    const regra = FILTROS.find((f) => f.id === filtro)!.casa;
    return casos
      .filter(regra)
      .filter((c) => !tipo || c.tipo === tipo)
      .filter((c) => !linha || c.linha === linha)
      .sort((a, b) => (b.risco ?? 0) - (a.risco ?? 0) || Date.parse(b.detectado_em) - Date.parse(a.detectado_em));
  }, [casos, filtro, tipo, linha]);

  // Agrupado: a linha com o caso mais urgente vem primeiro; dentro dela, a ordem de urgência se mantém.
  const grupos = useMemo(() => {
    const m = new Map<string, CasoResumo[]>();
    for (const c of visiveis) m.set(c.linha, [...(m.get(c.linha) ?? []), c]);
    return [...m.entries()];
  }, [visiveis]);

  const cartao = (c: CasoResumo) => {
    const riscoAlto = (c.risco ?? 0) >= 0.5;
    return (
      <li key={c.id}>
        <button className="caso-item" aria-current={c.id === selecionado} onClick={() => onSelecionar(c.id)}>
          <span className="linha1">
            <Etiqueta tom={c.prioridade}>{TIPO[c.tipo]}</Etiqueta>
            <span className="terciario num">{dataHora(c.detectado_em)}</span>
          </span>
          <span className="titulo">
            <span className="letreiro-linha pequeno">{c.linha}</span>
            <span>
              {c.stop_name ?? "Linha toda"}
              {c.sentido && <span className="sentido"> · sentido {c.sentido}</span>}
            </span>
          </span>
          {c.id_veiculo && <span className="meta">Veículo {c.id_veiculo}</span>}
          <span className="meta linha-status">
            <span className={STATUS_IA_TRABALHANDO.has(c.status) ? "ia" : ""}>{STATUS[c.status]}</span>
            {c.risco != null && <span className={riscoAlto ? "risco alto" : "risco"}>risco {riscoAlto ? "alto" : "baixo"}</span>}
          </span>
          {c.motivo_encerramento && (
            <span className="meta motivo-encerramento" title={c.motivo_encerramento}>
              {c.motivo_encerramento}
            </span>
          )}
          {c.confianca != null && (
            <span className="confianca-barra" title={`Confiança da IA: ${pct(c.confianca)}`}>
              <i style={{ width: pct(c.confianca) }} />
              <span>confiança {pct(c.confianca)}</span>
            </span>
          )}
          {c.progresso.length > 0 && (
            <span className="progresso" aria-label="Progresso dos agentes">
              {c.progresso.map((e, i) => (
                <span key={i} className={e.endsWith("…") ? "agora" : ""}>
                  {e}
                </span>
              ))}
            </span>
          )}
        </button>
      </li>
    );
  };

  return (
    <section className="cartao fila" aria-label="Fila de casos">
      <div className="fila-cab">
        <h2>Fila de casos</h2>
        <span className={`contador${contagem.aguardando > 0 ? " ativo" : ""}`}>
          <b>{contagem.aguardando}</b> aguardando você
        </span>
      </div>
      <div className="fila-opcoes">
        <label>
          <input type="checkbox" checked={agrupar} onChange={(e) => setAgrupar(e.target.checked)} /> Agrupar por linha
        </label>
        {onSom && (
          <label title="Toca um alerta quando chega caso novo de prioridade alta para você decidir">
            <input type="checkbox" checked={som} onChange={(e) => onSom(e.target.checked)} /> Som para prioridade alta
          </label>
        )}
      </div>

      <div className="segmentos" role="tablist" aria-label="Filtrar por status">
        {FILTROS.map((f) => (
          <button key={f.id} role="tab" aria-selected={filtro === f.id} onClick={() => setFiltro(f.id)}>
            {f.rotulo} <span className="num">{contagem[f.id]}</span>
          </button>
        ))}
      </div>
      <div className="filtros-extra">
        <select aria-label="Filtrar por tipo" value={tipo} onChange={(e) => setTipo(e.target.value as TipoEvento | "")}>
          <option value="">Todos os tipos</option>
          {tipos.map((t) => (
            <option key={t} value={t}>
              {TIPO[t]}
            </option>
          ))}
        </select>
        <select aria-label="Filtrar por linha" value={linha} onChange={(e) => setLinha(e.target.value)}>
          <option value="">Todas as linhas</option>
          {linhas.map((l) => (
            <option key={l} value={l}>
              Linha {l}
            </option>
          ))}
        </select>
      </div>

      {sentinela && (
        <p className={`estado-sentinela${sentinela.detalhe.startsWith("ativa") ? "" : " aquecendo"}`} title={sentinela.detalhe}>
          <b>Detecção ao vivo:</b> {sentinela.detalhe}
        </p>
      )}
      {erro && <p className="vazio erro">{erro}</p>}
      <ul className="lista-casos">
        {agrupar
          ? grupos.map(([l, lista]) => (
              <li key={`g-${l}`} className="grupo-linha">
                <div className="grupo-cab">
                  <span className="letreiro-linha pequeno">{l}</span>
                  <span>
                    {lista.length} {lista.length === 1 ? "caso" : "casos"}
                  </span>
                </div>
                <ul className="lista-grupo">{lista.map((c) => cartao(c))}</ul>
              </li>
            ))
          : visiveis.map((c) => cartao(c))}
        {visiveis.length === 0 && !erro && (
          <li className="vazio">{filtro === "aguardando" ? "Nada esperando você agora. A IA encaminha aqui só o que precisa de decisão humana." : "Nenhum caso neste filtro."}</li>
        )}
      </ul>
    </section>
  );
}
