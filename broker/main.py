"""
BROKER WALLY — intermediador de controle de acesso sem custódia de dados pessoais.
Serviço no Render: https://wally-5yxw.onrender.com

  1. POST /acesso             -> Chamado pelo Wally / leitor na catraca.
                                 Envia apenas o UID físico ou código HCE (nunca RA)
                                 para GET /validar no sistema legado e grava só
                                 {timestamp, token, recurso, autorizado, motivo}.
  2. POST /wallet/provisionar -> Chamado pelo UniGestão ao clicar em "Adicionar à Wallet"
                                 (ou ao vincular/clonar carteirinha física) para validar UID/HCE.
  3. GET /logs                -> Consumido pelo painel UniGestão, Wally e Demo Broker.
"""

import os
from datetime import datetime
from typing import Optional

import requests
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Broker Wally (Intermediador de Acesso)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

LEGACY_SYSTEM_URL = os.environ.get(
    "LEGACY_SYSTEM_URL",
    "https://legacy-system-cyc5.onrender.com",
).rstrip("/")

LOGS: list[dict] = []


class PedidoAcesso(BaseModel):
    token: str    # UID da carteirinha ou código HCE (nunca RA)
    recurso: str = "catraca_principal"


class PedidoProvisionamento(BaseModel):
    token: str    # UID da carteirinha ou código HCE (nunca RA)
    origem: str = "portal_unigestao"  # "portal_unigestao" | "copia_carteirinha_fisica" | "app_android"


def consultar_legado(token: str, recurso: str) -> tuple[bool, str, list[str]]:
    try:
        resposta = requests.get(
            f"{LEGACY_SYSTEM_URL}/validar",
            params={"id": token, "recurso": recurso},
            timeout=12,
        )
        resposta.raise_for_status()
        dados = resposta.json()
        return (
            bool(dados.get("autorizado", False)),
            dados.get("status_geral", "indisponivel"),
            list(dados.keys()),
        )
    except requests.exceptions.RequestException:
        return False, "sistema_instituicao_indisponivel", []


@app.post("/acesso")
def solicitar_acesso(pedido: PedidoAcesso):
    token_limpo = pedido.token.strip().upper()
    autorizado, motivo, campos = consultar_legado(token_limpo, pedido.recurso)

    registro = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "token": token_limpo,
        "recurso": pedido.recurso,
        "autorizado": autorizado,
        "motivo": motivo,
        "campos_recebidos_da_instituicao": campos,
    }
    LOGS.append(registro)
    return registro


@app.post("/wallet/provisionar")
def provisionar_wallet(pedido: PedidoProvisionamento):
    """
    Valida no sistema legado se o UID físico ou código HCE está ativo
    antes de emitir/clonar o passe na Wallet. Nunca recebe dados pessoais.
    """
    token_limpo = pedido.token.strip().upper()
    autorizado, motivo, campos = consultar_legado(token_limpo, "catraca_principal")

    registro = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "token": token_limpo,
        "recurso": f"wallet:{pedido.origem}",
        "autorizado": autorizado,
        "motivo": motivo,
        "campos_recebidos_da_instituicao": campos or ["autorizado", "status_geral"],
    }
    LOGS.append(registro)
    return registro


@app.get("/logs")
def listar_logs(token: Optional[str] = Query(None)):
    lista = list(reversed(LOGS))
    if token:
        alvo = token.strip().upper()
        lista = [log for log in lista if log["token"] == alvo]
    return {"total": len(lista), "logs": lista}


@app.get("/")
def health():
    return {"servico": "broker-wally", "status": "online", "legacy_url": LEGACY_SYSTEM_URL}
