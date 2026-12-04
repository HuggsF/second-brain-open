"""Identidade pelo Cloudflare Access: confere o JWT (RS256) e traduz o e-mail em papel.

O papel vem de um mapa e-mail -> papel; quem não está no mapa é recusado, nunca recebe papel padrão.
"""
from __future__ import annotations

import functools
import json
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Literal, Optional

import jwt
import yaml
from jwt.algorithms import RSAAlgorithm
from starlette.responses import JSONResponse

Papel = Literal["mantenedor", "colaboradora"]
PAPEIS = ("mantenedor", "colaboradora")
CABECALHO = "Cf-Access-Jwt-Assertion"


@dataclass(frozen=True)
class Identidade:
    email: str
    papel: Papel


class AcessoNegado(Exception):
    def __init__(self, status: int, motivo: str):
        super().__init__(motivo)
        self.status = status


class ChavesAccess:
    """Chaves públicas do time (`/cdn-cgi/access/certs`), em cache por 1 h."""

    def __init__(self, equipe: str = "", buscar: Optional[Callable[[], dict]] = None, ttl: float = 3600,
                 relogio: Callable[[], float] = time.monotonic, intervalo_busca: float = 60):
        self._buscar = buscar or (lambda: self._baixar(equipe))
        self._ttl, self._relogio, self._intervalo = ttl, relogio, intervalo_busca
        self._chaves: Dict[str, object] = {}
        self._carregada = float("-inf")
        self._tentada = float("-inf")

    @staticmethod
    def _baixar(equipe: str) -> dict:
        with urllib.request.urlopen(f"https://{equipe}/cdn-cgi/access/certs", timeout=10) as r:
            return json.load(r)

    def _atualizar(self) -> bool:
        """Uma tentativa por intervalo, com sucesso ou não; em falha, as chaves boas anteriores ficam."""
        self._tentada = self._relogio()
        try:
            self._chaves = {j["kid"]: RSAAlgorithm.from_jwk(json.dumps(j)) for j in self._buscar()["keys"]}
        except Exception:  # rede, JSON, formato: tudo é "chaves indisponíveis"
            return False
        self._carregada = self._tentada
        return True

    def chave(self, kid):
        if not isinstance(kid, str) or not kid:
            raise AcessoNegado(401, "token inválido")
        agora = self._relogio()
        vencida = agora - self._carregada > self._ttl
        if (vencida or kid not in self._chaves) and agora - self._tentada >= self._intervalo:
            falhou = not self._atualizar()
            if falhou and not self._chaves:
                raise AcessoNegado(503, "chaves do Access indisponíveis")
        if kid not in self._chaves:
            raise AcessoNegado(401, "chave desconhecida")
        return self._chaves[kid]


def ler_mapa(caminho: Path) -> Dict[str, Papel]:
    dados = yaml.safe_load(Path(caminho).read_text(encoding="utf-8")) or {}
    if not isinstance(dados, dict) or any(p not in PAPEIS for p in dados.values()):
        raise ValueError(f"mapa de papéis inválido; papéis aceitos: {', '.join(PAPEIS)}")
    return {str(e).strip().lower(): p for e, p in dados.items()}


def identificar(token: Optional[str], *, chaves: ChavesAccess, audiencia: str, mapa: Dict[str, Papel],
                agora: datetime) -> Identidade:
    if not token:
        raise AcessoNegado(401, "sem token")
    try:
        kid = jwt.get_unverified_header(token).get("kid") or ""
        # a validade é conferida abaixo contra `agora`, para o relógio ser injetável
        dados = jwt.decode(token, chaves.chave(kid), algorithms=["RS256"], audience=audiencia,
                           options={"verify_exp": False, "require": ["exp"]})
    except jwt.PyJWTError as exc:
        raise AcessoNegado(401, "token inválido") from exc
    if not isinstance(dados["exp"], (int, float)) or dados["exp"] <= agora.timestamp():
        raise AcessoNegado(401, "token vencido")
    email = str(dados.get("email") or "").strip().lower()
    papel = mapa.get(email)
    if papel is None:
        raise AcessoNegado(403, "e-mail sem papel")
    return Identidade(email, papel)


# -- o que cada papel vê ------------------------------------------------------------------------------------

def ve_projeto(ident: Identidade, ficha: Optional[Dict[str, Any]]) -> bool:
    """Mantenedor vê toda ficha; os outros só a que os lista em `papeis` (sem o campo, só o mantenedor)."""
    if ident.papel == "mantenedor":
        return True
    papeis = (ficha or {}).get("papeis")
    return isinstance(papeis, list) and ident.papel in papeis


def ve_demanda(ident: Identidade, projeto: Optional[str], ficha: Optional[Dict[str, Any]] = None) -> bool:
    """A demanda segue a ficha do projeto dela; sem projeto (ou sem ficha), só o mantenedor vê."""
    if ident.papel == "mantenedor":
        return True
    return bool(projeto) and ficha is not None and ve_projeto(ident, ficha)


def exige(*papeis: Papel):
    """Decorador de rota: quem não tem um dos papéis recebe 403, antes de a rota ler qualquer coisa."""
    def decorar(rota):
        @functools.wraps(rota)
        async def envolta(request):
            if request.state.identidade.papel not in papeis:
                return JSONResponse({"erro": "sem acesso"}, status_code=403)
            return await rota(request)
        return envolta
    return decorar
