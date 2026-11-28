"""Autenticação do operador da SMTR.

- Senhas guardadas só como hash scrypt (biblioteca padrão), nunca em texto.
- Sessão por token assinado com HMAC-SHA256 e prazo de validade (padrão 12 h).
- Limite de 10 tentativas de login por IP a cada 5 minutos.

Operadores vêm da variável OPERADORES (JSON):
    OPERADORES='[{"usuario": "daniel", "nome": "Daniel Lima", "senha": "..."}]'
Sem ela, existe só o operador de demonstração (OPERADOR_DEMO_USUARIO / OPERADOR_DEMO_SENHA).
O passageiro não precisa de login.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

VALIDADE_S = int(os.getenv("SESSAO_HORAS", "12")) * 3600
_SEGREDO = (os.getenv("SEGREDO_SESSAO") or secrets.token_hex(32)).encode()


@dataclass(frozen=True)
class Operador:
    usuario: str
    nome: str


class CredenciaisInvalidas(Exception):
    pass


class MuitasTentativas(Exception):
    pass


class SessaoInvalida(Exception):
    pass


def _hash(senha: str, sal: bytes) -> bytes:
    return hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1, dklen=32)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Autenticador:
    def __init__(self, operadores: list[dict]) -> None:
        self._usuarios: dict[str, tuple[Operador, bytes, bytes]] = {}
        for o in operadores:
            sal = secrets.token_bytes(16)
            usuario = o["usuario"].strip().lower()
            self._usuarios[usuario] = (Operador(usuario, o.get("nome") or usuario), sal, _hash(o["senha"], sal))
        self._tentativas: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def entrar(self, usuario: str, senha: str, ip: str) -> tuple[str, Operador, int]:
        agora = time.time()
        with self._lock:
            fila = self._tentativas[ip]
            while fila and fila[0] < agora - 300:
                fila.popleft()
            if len(fila) >= 10:
                raise MuitasTentativas
            fila.append(agora)
        registro = self._usuarios.get(usuario.strip().lower())
        # compara mesmo quando o usuário não existe, para não revelar quais usuários existem
        sal = registro[1] if registro else b"\0" * 16
        esperado = registro[2] if registro else b"\1" * 32
        if not hmac.compare_digest(_hash(senha, sal), esperado) or registro is None:
            raise CredenciaisInvalidas
        operador = registro[0]
        expira = int(agora + VALIDADE_S)
        return self._emitir(operador, expira), operador, expira

    def _emitir(self, operador: Operador, expira: int) -> str:
        corpo = _b64(json.dumps({"u": operador.usuario, "n": operador.nome, "exp": expira}).encode())
        assinatura = _b64(hmac.new(_SEGREDO, corpo.encode(), hashlib.sha256).digest())
        return f"{corpo}.{assinatura}"

    def validar(self, token: str) -> Operador:
        try:
            corpo, assinatura = token.split(".")
            certa = _b64(hmac.new(_SEGREDO, corpo.encode(), hashlib.sha256).digest())
            if not hmac.compare_digest(certa, assinatura):
                raise SessaoInvalida
            dados = json.loads(_unb64(corpo))
        except (ValueError, json.JSONDecodeError) as e:
            raise SessaoInvalida from e
        if dados.get("exp", 0) < time.time():
            raise SessaoInvalida
        if dados.get("u") not in self._usuarios:
            raise SessaoInvalida
        return Operador(dados["u"], dados["n"])


def _operadores_configurados() -> list[dict]:
    bruto = os.getenv("OPERADORES")
    if bruto:
        return json.loads(bruto)
    return [
        {
            "usuario": os.getenv("OPERADOR_DEMO_USUARIO", "operador"),
            "nome": os.getenv("OPERADOR_DEMO_NOME", "Operador de demonstração"),
            "senha": os.getenv("OPERADOR_DEMO_SENHA", "onda-demo-2026"),
        }
    ]


autenticador = Autenticador(_operadores_configurados())
