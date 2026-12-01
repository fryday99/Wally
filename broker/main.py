"""
BROKER WALLY — intermediador de controle de acesso sem custódia de dados pessoais.
Serviço no Render: https://wally-5yxw.onrender.com

  1. POST /acesso             -> Chamado pela Wallet / simulador de catraca.
                                 Envia apenas o UID físico ou código HCE (nunca RA)
                                 para GET /validar no sistema institucional e grava só
                                 {timestamp, token, recurso, autorizado, motivo}.
  2. POST /validar            -> Rota compatível com o ESP32 (codigo_esp32.txt) e APK.
                                 Recebe {"uid": "..."} ou {"codigo_hce": "..."}, valida
                                 no sistema institucional sem custodiar dados pessoais
                                 e responde HTTP 200 {"autorizado": true} ou HTTP 403.
  3. POST /vincular           -> Proxy opcional para o App Android / Wallet associar
                                 a carteirinha física no banco de dados.
  4. POST /wallet/provisionar -> Valida UID/HCE antes de emitir o passe na Wallet.
  5. GET /logs                -> Histórico de acessos (sem dados pessoais).
"""

import os
from datetime import datetime
from typing import Optional

import requests
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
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


class PedidoValidarCatraca(BaseModel):
    uid: Optional[str] = None
    codigo_hce: Optional[str] = None
    token: Optional[str] = None
    recurso: str = "catraca_principal"


class PedidoVincular(BaseModel):
    uid_fisico: Optional[str] = None
    uid: Optional[str] = None
    ra: Optional[str] = None
    matricula: Optional[str] = None


class PedidoProvisionamento(BaseModel):
    token: str    # UID da carteirinha ou código HCE (nunca RA)
    origem: str = "portal_unigestao"


def consultar_instituicao(token: str, recurso: str) -> tuple[bool, str, list[str]]:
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
    autorizado, motivo, campos = consultar_instituicao(token_limpo, pedido.recurso)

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


@app.post("/validar")
def validar_catraca_esp32(pedido: PedidoValidarCatraca):
    """Compatível com ESP32 (codigo_esp32.txt): HTTP 200 + {"autorizado":true}."""
    codigo = (pedido.uid or pedido.codigo_hce or pedido.token or "").strip().upper()
    if not codigo:
        return JSONResponse(status_code=400, content={"autorizado": False, "erro": "Código vazio"})

    autorizado, motivo, campos = consultar_instituicao(codigo, pedido.recurso)
    LOGS.append({
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "token": codigo,
        "recurso": f"esp32:{pedido.recurso}",
        "autorizado": autorizado,
        "motivo": motivo,
        "campos_recebidos_da_instituicao": campos,
    })

    if not autorizado:
        return JSONResponse(
            status_code=403,
            content={"autorizado": False, "erro": "Acesso negado", "status_geral": motivo},
        )
    return JSONResponse(
        status_code=200,
        content={"autorizado": True, "status_geral": motivo},
    )


@app.post("/vincular")
def vincular_proxy(pedido: PedidoVincular):
    """Encaminha a associação de carteirinha física (APK/Wallet) para persistir no banco."""
    try:
        r = requests.post(
            f"{LEGACY_SYSTEM_URL}/vincular",
            json=pedido.model_dump(exclude_none=True),
            timeout=12,
        )
        return JSONResponse(status_code=r.status_code, content=r.json())
    except requests.exceptions.RequestException:
        return JSONResponse(
            status_code=502,
            content={"autorizado": False, "erro": "Sistema institucional indisponível"},
        )


@app.post("/wallet/provisionar")
def provisionar_wallet(pedido: PedidoProvisionamento):
    """Valida se o UID físico ou código HCE está ativo antes de emitir o passe na Wallet."""
    token_limpo = pedido.token.strip().upper()
    autorizado, motivo, campos = consultar_instituicao(token_limpo, "catraca_principal")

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
    return {"servico": "broker-wally", "status": "online", "instituicao_url": LEGACY_SYSTEM_URL}
