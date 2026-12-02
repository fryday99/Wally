"""
BROKER WALLY — intermediador de controle de acesso sem custódia de dados pessoais.
Serviço no Render: https://wally-5yxw.onrender.com

  1. POST /acesso             -> Chamado pela Wallet / simulador de catraca.
                                 Envia apenas o UID físico ou código HCE (nunca RA)
                                 para GET /validar no sistema institucional e grava só
                                 {timestamp, token, recurso, autorizado, motivo, etapas_coleta}.
  2. POST /validar            -> Rota compatível com o ESP32 (codigo_esp32.txt) e APK.
                                 Recebe {"uid": "..."} ou {"codigo_hce": "..."}, valida
                                 no sistema institucional sem custodiar dados pessoais
                                 e responde HTTP 200 {"autorizado": true} ou HTTP 403.
  3. POST /vincular           -> Proxy opcional para o App Android / Wallet associar
                                 a carteirinha física no banco de dados.
  4. POST /wallet/provisionar -> Valida UID/HCE antes de emitir o passe na Wallet.
  5. GET /logs                -> Histórico de acessos com o passo a passo da coleta.
  6. GET /painel              -> Monitor ao vivo do Broker exibindo a coleta na catraca.
"""

import os
import time
from datetime import datetime
from typing import Optional

import requests
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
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
DADOS_NAO_COLETADOS = ["nome", "cpf", "ra", "data_nascimento", "endereco", "telefone", "email"]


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


def consultar_instituicao(token: str, recurso: str) -> tuple[bool, str, list[str], int]:
    inicio = time.perf_counter()
    try:
        resposta = requests.get(
            f"{LEGACY_SYSTEM_URL}/validar",
            params={"id": token, "recurso": recurso},
            timeout=12,
        )
        resposta.raise_for_status()
        dados = resposta.json()
        duracao_ms = int((time.perf_counter() - inicio) * 1000)
        return (
            bool(dados.get("autorizado", False)),
            dados.get("status_geral", "indisponivel"),
            list(dados.keys()),
            duracao_ms,
        )
    except requests.exceptions.RequestException:
        duracao_ms = int((time.perf_counter() - inicio) * 1000)
        return False, "sistema_instituicao_indisponivel", [], duracao_ms


def construir_registro(
    token: str,
    recurso: str,
    origem_leitura: str,
    autorizado: bool,
    motivo: str,
    campos: list[str],
    duracao_ms: int,
) -> dict:
    campos_recebidos = campos or ["autorizado", "status_geral"]
    etapas_coleta = [
        {
            "etapa": 1,
            "titulo": "Leitura na Catraca",
            "detalhe": f"Origem: {origem_leitura} · Recebido apenas token opaco '{token}' (sem nome/CPF/RA).",
            "dados_trafegados": {"token": token, "recurso": recurso},
        },
        {
            "etapa": 2,
            "titulo": "Consulta ao Banco Institucional",
            "detalhe": f"Broker enviou GET /validar?id={token}&recurso={recurso} ({duracao_ms} ms).",
            "dados_trafegados": {"id": token, "recurso": recurso},
        },
        {
            "etapa": 3,
            "titulo": "Filtragem LGPD (Resposta Mínima)",
            "detalhe": f"Broker recebeu somente {campos_recebidos}. Dados pessoais permaneceram isolados.",
            "campos_recebidos": campos_recebidos,
            "dados_nao_coletados": DADOS_NAO_COLETADOS,
        },
        {
            "etapa": 4,
            "titulo": "Decisão da Catraca",
            "detalhe": f"{'LIBERADO' if autorizado else 'NEGADO'} · motivo: {motivo}.",
            "autorizado": autorizado,
            "motivo": motivo,
        },
    ]
    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "token": token,
        "recurso": recurso,
        "origem_leitura": origem_leitura,
        "autorizado": autorizado,
        "motivo": motivo,
        "duracao_ms": duracao_ms,
        "campos_recebidos_da_instituicao": campos_recebidos,
        "dados_nao_coletados": DADOS_NAO_COLETADOS,
        "etapas_coleta": etapas_coleta,
    }


@app.post("/acesso")
def solicitar_acesso(pedido: PedidoAcesso):
    token_limpo = pedido.token.strip().upper()
    autorizado, motivo, campos, duracao_ms = consultar_instituicao(token_limpo, pedido.recurso)
    registro = construir_registro(
        token=token_limpo,
        recurso=pedido.recurso,
        origem_leitura="Wallet / Simulador",
        autorizado=autorizado,
        motivo=motivo,
        campos=campos,
        duracao_ms=duracao_ms,
    )
    LOGS.append(registro)
    return registro


@app.post("/validar")
def validar_catraca_esp32(pedido: PedidoValidarCatraca):
    """Compatível com ESP32 (codigo_esp32.txt): HTTP 200 + {"autorizado":true}."""
    codigo = (pedido.uid or pedido.codigo_hce or pedido.token or "").strip().upper()
    if not codigo:
        return JSONResponse(status_code=400, content={"autorizado": False, "erro": "Código vazio"})

    origem = "ESP32 / Celular HCE" if pedido.codigo_hce else "ESP32 / Cartão Físico"
    autorizado, motivo, campos, duracao_ms = consultar_instituicao(codigo, pedido.recurso)
    registro = construir_registro(
        token=codigo,
        recurso=f"esp32:{pedido.recurso}",
        origem_leitura=origem,
        autorizado=autorizado,
        motivo=motivo,
        campos=campos,
        duracao_ms=duracao_ms,
    )
    LOGS.append(registro)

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
    autorizado, motivo, campos, duracao_ms = consultar_instituicao(token_limpo, "catraca_principal")
    registro = construir_registro(
        token=token_limpo,
        recurso=f"wallet:{pedido.origem}",
        origem_leitura=f"Provisionamento ({pedido.origem})",
        autorizado=autorizado,
        motivo=motivo,
        campos=campos,
        duracao_ms=duracao_ms,
    )
    LOGS.append(registro)
    return registro


@app.get("/logs")
def listar_logs(token: Optional[str] = Query(None)):
    lista = list(reversed(LOGS))
    if token:
        alvo = token.strip().upper()
        lista = [log for log in lista if log["token"] == alvo]
    return {"total": len(lista), "logs": lista}


@app.get("/painel", response_class=HTMLResponse)
def painel_broker():
    return """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Broker Wally — Coleta de Informações em Tempo Real</title>
<style>
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,sans-serif;background:#0b1320;color:#e2e8f0;padding:24px}
  .wrap{max-width:960px;margin:0 auto;display:grid;gap:18px}
  header{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;border-bottom:1px solid #24344d;padding-bottom:14px}
  h1{margin:0;font-size:20px}
  .live{display:inline-flex;align-items:center;gap:7px;background:#102a1c;color:#4ade80;border:1px solid #1f5c39;padding:6px 12px;border-radius:999px;font-size:12.5px;font-weight:700}
  .live i{width:8px;height:8px;border-radius:50%;background:#22c55e}
  .card{background:#131f33;border:1px solid #24344d;border-radius:14px;padding:18px}
  .steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:12px}
  .step{background:#0b1320;border:1px solid #24344d;border-radius:10px;padding:12px}
  .step b{display:block;color:#38bdf8;font-size:13px;margin-bottom:6px}
  .step p{margin:0;font-size:12.5px;color:#cbd5e1;line-height:1.4}
  .pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:700}
  .pill.ok{background:rgba(34,197,94,.16);color:#4ade80}
  .pill.err{background:rgba(239,68,68,.16);color:#f87171}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th,td{text-align:left;padding:9px 10px;border-bottom:1px solid #24344d}
  th{color:#94a3b8;font-size:11.5px;text-transform:uppercase}
  tr.row-click{cursor:pointer}
  tr.row-click:hover{background:#192942}
  code{background:#0b1320;padding:2px 6px;border-radius:5px;font-size:12px}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>🛡️ Broker Wally — Monitor de Coleta na Catraca</h1>
    <span class="live"><i></i>Ao vivo (atualiza a cada 2,5s)</span>
  </header>

  <section class="card" id="latest-card">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
      <strong id="latest-title">Aguardando passagem na catraca...</strong>
      <span id="latest-badge"></span>
    </div>
    <div class="steps" id="latest-steps"></div>
  </section>

  <section class="card">
    <h2 style="margin:0 0 10px;font-size:15px">Últimas passagens registradas (clique para inspecionar)</h2>
    <table>
      <thead><tr><th>Hora</th><th>Origem</th><th>Token (UID / HCE)</th><th>Campos Recebidos</th><th>Tempo</th><th>Decisão</th></tr></thead>
      <tbody id="tbody"></tbody>
    </table>
  </section>
</div>
<script>
let selectedIdx = 0;
let logsCache = [];
function renderTrace(log) {
  if (!log) return;
  document.getElementById('latest-title').innerHTML =
    `Passagem: <code>${log.token}</code> · ${log.origem_leitura || log.recurso} · ${log.timestamp.replace('T',' ')}`;
  document.getElementById('latest-badge').innerHTML =
    `<span class="pill ${log.autorizado ? 'ok' : 'err'}">${log.autorizado ? 'LIBERADO' : 'NEGADO'} (${log.motivo})</span>`;
  document.getElementById('latest-steps').innerHTML = (log.etapas_coleta || []).map(e => `
    <div class="step">
      <b>${e.etapa}. ${e.titulo}</b>
      <p>${e.detalhe}</p>
    </div>
  `).join('');
}
async function carregar() {
  try {
    const r = await fetch('/logs');
    const d = await r.json();
    logsCache = d.logs || [];
    if (logsCache.length) renderTrace(logsCache[selectedIdx] || logsCache[0]);
    document.getElementById('tbody').innerHTML = logsCache.map((l, i) => `
      <tr class="row-click" onclick="selectedIdx=${i};renderTrace(logsCache[${i}])">
        <td>${l.timestamp.replace('T',' ')}</td>
        <td>${l.origem_leitura || l.recurso}</td>
        <td><code>${l.token}</code></td>
        <td><code>${(l.campos_recebidos_da_instituicao || []).join(', ')}</code></td>
        <td>${l.duracao_ms ?? '—'} ms</td>
        <td><span class="pill ${l.autorizado ? 'ok' : 'err'}">${l.autorizado ? 'Liberado' : 'Negado'}</span></td>
      </tr>
    `).join('') || '<tr><td colspan="6" style="color:#94a3b8;text-align:center;padding:24px">Nenhuma passagem na catraca ainda.</td></tr>';
  } catch (_) {}
}
carregar();
setInterval(carregar, 2500);
</script>
</body>
</html>"""


@app.get("/")
def health():
    return {"servico": "broker-wally", "status": "online", "instituicao_url": LEGACY_SYSTEM_URL}
