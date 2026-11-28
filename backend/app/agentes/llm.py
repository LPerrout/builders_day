"""Acesso aos modelos de linguagem pelo OpenRouter.

Um cliente só para todos os agentes. O modelo de cada agente vem do config, no formato
`openrouter:<fornecedor>/<modelo>` (ex.: `openrouter:openai/gpt-oss-120b`). Trocar de modelo
é só mudar a variável de ambiente.

O que este módulo garante:
- timeout por chamada, nova tentativa em erro temporário (429/5xx) e modelo reserva;
- custo e tokens de cada chamada (o OpenRouter devolve o custo em `usage.cost`);
- laço de ferramentas com limite de chamadas e prazo total (`rodar_agente`);
- **recibos**: cada resultado de ferramenta ganha um id (`R1`, `R2`...). O agente cita esse id
  em `Prova.ref`, e o código confere depois que a prova veio mesmo de uma consulta feita.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from ..dominio.modelos import PassoAgente

URL_PADRAO = "https://openrouter.ai/api/v1"
TIMEOUT_CHAMADA_S = 45.0
TENTATIVAS = 2
MAX_RESULTADO_FERRAMENTA = 6000  # caracteres enviados ao modelo por resultado


class ErroLLM(RuntimeError):
    pass


class PrazoEstourado(ErroLLM):
    pass


class ErroTemporario(ErroLLM):
    """429, 5xx, timeout ou rede: vale tentar de novo."""


# ---------------------------------------------------------------------- modelos


def slug(modelo: str) -> str:
    """`openrouter:openai/gpt-oss-120b` → `openai/gpt-oss-120b`."""
    return modelo.split(":", 1)[1] if modelo.startswith("openrouter:") else modelo


def fornecedor(modelo: str) -> str:
    """`openrouter:anthropic/claude-haiku-4.5` → `anthropic`."""
    return slug(modelo).split("/", 1)[0].lower()


def mesmo_fornecedor(a: str, b: str) -> bool:
    return fornecedor(a) == fornecedor(b)


# ---------------------------------------------------------------------- respostas


@dataclass
class ChamadaFerramenta:
    id: str
    nome: str
    argumentos: dict[str, Any]
    argumentos_brutos: str


@dataclass
class RespostaLLM:
    modelo: str  # o modelo que respondeu de fato (pode ser o reserva)
    texto: str
    chamadas: list[ChamadaFerramenta]
    mensagem: dict[str, Any]  # mensagem do assistente, para devolver ao histórico
    tokens_entrada: int = 0
    tokens_saida: int = 0
    custo_usd: float | None = None
    ms: int = 0
    fim: str | None = None  # finish_reason: "stop", "length", "tool_calls"...


@dataclass
class Ferramenta:
    nome: str
    descricao: str
    parametros: dict[str, Any]  # JSON Schema dos argumentos
    funcao: Callable[..., Any] | Callable[..., Awaitable[Any]]
    timeout_s: float = 10.0

    def esquema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.nome, "description": self.descricao, "parameters": self.parametros},
        }


@dataclass
class ResultadoAgente:
    texto: str
    modelo: str
    passos: list[PassoAgente] = field(default_factory=list)
    recibos: dict[str, dict[str, Any]] = field(default_factory=dict)  # id → {ferramenta, argumentos, resultado}
    chamadas_ferramenta: int = 0
    tokens: int = 0
    custo_usd: float = 0.0
    ms: int = 0
    estourou_limite: bool = False

    def json(self) -> dict[str, Any]:
        return extrair_json(self.texto)


# ---------------------------------------------------------------------- cliente


class ClienteLLM:
    def __init__(
        self,
        chave: str | None = None,
        url: str | None = None,
        transporte: httpx.AsyncBaseTransport | None = None,
        timeout_s: float = TIMEOUT_CHAMADA_S,
    ) -> None:
        self.chave = chave if chave is not None else os.getenv("OPENROUTER_API_KEY", "")
        self.url = (url or os.getenv("OPENROUTER_URL") or URL_PADRAO).rstrip("/")
        self.timeout_s = timeout_s
        self._transporte = transporte

    @property
    def configurado(self) -> bool:
        return bool(self.chave)

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.url,
            timeout=self.timeout_s,
            transport=self._transporte,
            headers={"Content-Type": "application/json"}
            | ({"Authorization": f"Bearer {self.chave}"} if self.chave else {}),
        )

    async def conversar(
        self,
        modelo: str,
        mensagens: list[dict[str, Any]],
        ferramentas: list[Ferramenta] | None = None,
        *,
        reserva: str | None = None,
        max_tokens: int = 1200,
        temperatura: float = 0.2,
        json_obrigatorio: bool = False,
        usar_ferramentas: bool = True,
        raciocinio: str | None = None,
    ) -> RespostaLLM:
        if not self.configurado:
            raise ErroLLM("OPENROUTER_API_KEY não configurada (veja backend/.env).")
        ultimo_erro: Exception | None = None
        for m in [modelo, *([reserva] if reserva else [])]:
            corpo: dict[str, Any] = {
                "model": slug(m),
                "messages": mensagens,
                "max_tokens": max_tokens,
                "temperature": temperatura,
                "usage": {"include": True},
            }
            if ferramentas:
                corpo["tools"] = [f.esquema() for f in ferramentas]
                corpo["tool_choice"] = "auto" if usar_ferramentas else "none"
            if json_obrigatorio:
                corpo["response_format"] = {"type": "json_object"}
            if raciocinio:
                # parâmetro unificado do OpenRouter; modelo sem raciocínio ignora
                corpo["reasoning"] = {"effort": raciocinio}
            for tentativa in range(TENTATIVAS):
                try:
                    return await self._enviar(corpo)
                except ErroTemporario as e:
                    ultimo_erro = e
                    await asyncio.sleep(0.5 * (tentativa + 1))
                except ErroLLM as e:
                    ultimo_erro = e
                    break  # erro definitivo neste modelo: tenta o reserva
        raise ErroLLM(f"Nenhum modelo respondeu: {ultimo_erro}")

    async def _enviar(self, corpo: dict[str, Any]) -> RespostaLLM:
        inicio = time.perf_counter()
        try:
            async with self._http() as http:
                r = await http.post("/chat/completions", json=corpo)
        except httpx.TimeoutException as e:
            raise ErroTemporario(f"timeout em {corpo['model']}") from e
        except httpx.HTTPError as e:
            raise ErroTemporario(f"falha de rede: {e}") from e
        ms = int((time.perf_counter() - inicio) * 1000)

        if r.status_code == 429 or r.status_code >= 500:
            raise ErroTemporario(f"{corpo['model']} respondeu {r.status_code}")
        dados = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in dados:
            msg = (dados.get("error") or {}).get("message") if isinstance(dados.get("error"), dict) else r.text
            raise ErroLLM(f"{corpo['model']} respondeu {r.status_code}: {str(msg)[:300]}")

        escolha = (dados.get("choices") or [{}])[0]
        mensagem = escolha.get("message") or {}
        chamadas = []
        for c in mensagem.get("tool_calls") or []:
            bruto = (c.get("function") or {}).get("arguments") or "{}"
            try:
                args = json.loads(bruto) if bruto.strip() else {}
            except json.JSONDecodeError:
                args = {}
            chamadas.append(ChamadaFerramenta(c.get("id", ""), c["function"]["name"], args, bruto))
        uso = dados.get("usage") or {}
        return RespostaLLM(
            modelo=dados.get("model") or corpo["model"],
            texto=mensagem.get("content") or "",
            chamadas=chamadas,
            mensagem={k: v for k, v in mensagem.items() if k in ("role", "content", "tool_calls")}
            | {"role": "assistant"},
            tokens_entrada=int(uso.get("prompt_tokens") or 0),
            tokens_saida=int(uso.get("completion_tokens") or 0),
            custo_usd=uso.get("cost"),
            ms=ms,
            fim=escolha.get("finish_reason"),
        )

    async def modelos_disponiveis(self) -> set[str]:
        async with self._http() as http:
            r = await http.get("/models")
        r.raise_for_status()
        return {m["id"] for m in r.json().get("data", [])}


# ---------------------------------------------------------------------- laço de agente


def _agora_utc() -> datetime:
    return datetime.now(UTC)


async def _executar(ferramenta: Ferramenta, args: dict[str, Any]) -> Any:
    if inspect.iscoroutinefunction(ferramenta.funcao):
        coro = ferramenta.funcao(**args)
    else:
        coro = asyncio.to_thread(ferramenta.funcao, **args)
    return await asyncio.wait_for(coro, timeout=ferramenta.timeout_s)


def _resumir(valor: Any, limite: int = 160) -> str:
    texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, default=str)
    return texto if len(texto) <= limite else texto[: limite - 1] + "…"


async def rodar_agente(
    cliente: ClienteLLM,
    *,
    agente: str,
    modelo: str,
    sistema: str,
    usuario: str,
    ferramentas: list[Ferramenta] | None = None,
    reserva: str | None = None,
    max_chamadas: int = 6,
    prazo_s: float = 60.0,
    json_final: bool = True,
    max_tokens: int = 1500,
    agora: Callable[[], datetime] = _agora_utc,
    prefixo_recibo: str = "R",
    raciocinio: str | None = "low",
    temperatura: float = 0.2,
) -> ResultadoAgente:
    """Roda um agente com ferramentas até ele dar a resposta final.

    - Cada ferramenta chamada vira um passo registrado e ganha um recibo (`R1`, `R2`...).
    - Passou de `max_chamadas` ou do prazo: o agente é obrigado a responder com o que tem,
      e `estourou_limite` fica True (a política trata como "não verificado").
    """
    ferramentas = ferramentas or []
    por_nome = {f.nome: f for f in ferramentas}
    mensagens: list[dict[str, Any]] = [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]
    res = ResultadoAgente(texto="", modelo=modelo)
    inicio = time.perf_counter()

    def restante() -> float:
        return prazo_s - (time.perf_counter() - inicio)

    def contabilizar(r: RespostaLLM, acao: str, resumo: str) -> None:
        res.modelo = r.modelo
        res.tokens += r.tokens_entrada + r.tokens_saida
        res.custo_usd += r.custo_usd or 0.0
        res.passos.append(
            PassoAgente(
                em=agora(),
                agente=agente,
                acao=acao,
                resumo=resumo,
                ms=r.ms,
                tokens=r.tokens_entrada + r.tokens_saida,
                custo_usd=r.custo_usd,
            )
        )

    cobrou_resposta = False
    while True:
        limite = res.chamadas_ferramenta >= max_chamadas or restante() <= 5
        pode_usar = bool(ferramentas) and not limite and not cobrou_resposta
        if ferramentas and limite:
            res.estourou_limite = True  # vai responder sem poder consultar mais nada
        try:
            r = await asyncio.wait_for(
                cliente.conversar(
                    modelo,
                    mensagens,
                    ferramentas if ferramentas else None,
                    reserva=reserva,
                    max_tokens=max_tokens,
                    usar_ferramentas=pode_usar,
                    raciocinio=raciocinio,
                    temperatura=temperatura,
                    json_obrigatorio=json_final and not ferramentas,
                ),
                timeout=max(restante(), 5),
            )
        except TimeoutError as e:
            raise PrazoEstourado(f"{agente}: prazo de {prazo_s:.0f}s estourado") from e

        if not r.chamadas or not pode_usar:
            vazio = not r.texto.strip()
            if not vazio and json_final:
                try:
                    extrair_json(r.texto)
                except ErroLLM:
                    vazio = True  # JSON cortado (limite de tokens) ou ausente: trata como sem resposta
            contabilizar(
                r, "resposta", _resumir(r.texto) if not vazio else f"resposta sem JSON válido ({r.fim or 'sem motivo'})"
            )
            if vazio and not cobrou_resposta:
                # modelos com raciocínio às vezes gastam o limite pensando e devolvem texto vazio:
                # pede a resposta final uma vez, sem ferramentas e com mais espaço
                cobrou_resposta = True
                max_tokens = max_tokens * 2
                mensagens.append(
                    {"role": "user", "content": "Responda agora apenas com o objeto JSON final, completo e conciso."}
                )
                continue
            res.texto = r.texto
            break

        contabilizar(r, "pensou", f"pediu {', '.join(c.nome for c in r.chamadas)}")
        mensagens.append(r.mensagem)
        for c in r.chamadas:
            res.chamadas_ferramenta += 1
            recibo = f"{prefixo_recibo}{len(res.recibos) + 1}"
            t0 = time.perf_counter()
            f = por_nome.get(c.nome)
            if f is None:
                conteudo: dict[str, Any] = {"erro": f"ferramenta '{c.nome}' não existe"}
            elif res.chamadas_ferramenta > max_chamadas:
                conteudo = {"erro": "limite de consultas atingido; responda com o que já tem"}
            else:
                try:
                    conteudo = {"recibo": recibo, "dados": await _executar(f, c.argumentos)}
                    res.recibos[recibo] = {
                        "ferramenta": c.nome,
                        "argumentos": c.argumentos,
                        "resultado": conteudo["dados"],
                    }
                except TimeoutError:
                    conteudo = {"erro": f"'{c.nome}' passou de {f.timeout_s:.0f}s"}
                except Exception as e:  # a ferramenta falhou: o agente precisa saber, não o processo cair
                    conteudo = {"erro": f"{type(e).__name__}: {e}"}
            texto = json.dumps(conteudo, ensure_ascii=False, default=str)
            if len(texto) > MAX_RESULTADO_FERRAMENTA:
                texto = texto[:MAX_RESULTADO_FERRAMENTA] + '…"(cortado)"'
            mensagens.append({"role": "tool", "tool_call_id": c.id, "content": texto})
            res.passos.append(
                PassoAgente(
                    em=agora(),
                    agente=agente,
                    acao=c.nome,
                    resumo=(f"[{recibo}] " if recibo in res.recibos else "")
                    + f"{_resumir(c.argumentos, 80)} → {_resumir(conteudo.get('dados', conteudo))}",
                    ms=int((time.perf_counter() - t0) * 1000),
                )
            )

    res.ms = int((time.perf_counter() - inicio) * 1000)
    return res


# ---------------------------------------------------------------------- JSON e recibos

_CERCA = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extrair_json(texto: str) -> dict[str, Any]:
    """Pega o objeto JSON da resposta, mesmo com cerca ``` ou texto em volta."""
    candidatos = [m.group(1) for m in _CERCA.finditer(texto)] + [texto]
    for c in candidatos:
        c = c.strip()
        i, j = c.find("{"), c.rfind("}")
        if i == -1 or j <= i:
            continue
        try:
            valor = json.loads(c[i : j + 1])
        except json.JSONDecodeError:
            continue
        if isinstance(valor, dict):
            return valor
    raise ErroLLM(f"A resposta não trouxe um objeto JSON: {texto[:200]!r}")


def proxima_rodada(caso: Any, agente: str) -> int:
    """1 na primeira execução do agente neste caso, 2 na segunda (contestação)..."""
    return 1 + max((r.rodada for r in caso.recibos if r.agente == agente), default=0)


def guardar_recibos(caso: Any, resultado: ResultadoAgente, agente: str, rodada: int, em: datetime) -> int:
    """Copia o dado completo de cada recibo da execução para o caso. Devolve quantos foram guardados."""
    from ..dominio.modelos import Recibo

    existentes = {r.id for r in caso.recibos}
    novos = [
        Recibo(
            id=rid,
            agente=agente,
            rodada=rodada,
            ferramenta=str(r["ferramenta"]),
            argumentos=dict(r.get("argumentos") or {}),
            resultado=r.get("resultado"),
            em=em,
        )
        for rid, r in resultado.recibos.items()
        if rid not in existentes
    ]
    caso.recibos.extend(novos)
    return len(novos)


def recibos_validos(refs: list[str], resultado: ResultadoAgente) -> list[bool]:
    """Para cada `Prova.ref`, diz se ela cita um recibo emitido nesta execução."""
    emitidos = set(resultado.recibos)
    return [any(r.strip() in emitidos for r in re.split(r"[,\s;]+", ref) if r.strip()) for ref in refs]
