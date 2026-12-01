"""
SISTEMA LEGADO (UFABC - SIGAA / UniGestão Backend) — sistema institucional da universidade.
Serviço no Render: https://legacy-system-cyc5.onrender.com

Expõe:
  1. GET / e GET /admin           -> Portal administrativo com visual oficial do SIGAA,
                                     banco SQLite alterável (`instituicao.db`), scanner NFC
                                     pelo celular e emissão/cópia para a Wallet do usuário.
  2. GET /validar?id=X&recurso=Y  -> ÚNICA rota chamada pelo Broker.
                                     Aceita SOMENTE `uid_carteirinha` ou `codigo_hce`
                                     (recusa RA diretamente para proteger o aluno).
  3. POST /vincular               -> Compatível com o App Android (`carterinha_123_(1).apk`)
                                     e com o Wally Mobile Wallet.
  4. POST /api/wallet/associar-ra -> Permite ao usuário da Wallet associar um UID lido via NFC
                                     ao seu RA no banco legado e emitir a carteirinha.
  5. /api/admin/* e /interno/*    -> CRUD completo do banco legado e logs do scanner NFC.
"""

import base64
import html
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "instituicao.db")
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")

WALLY_LOGO_B64 = (
    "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"
    "7mQ6uQ//9J5dXRnCImq0iP8t18J40y9fA0S0+001wL5X9w+uV76d2qQ/0O4R4iHefP8jW/dkYhEH"
    "zJ69pN/z2Q1m/9uvX4MAhL4W7t35kV27v6q07s29/Q/+arXjRJVW0kJ1y0t698mX7k2fP29M/0Av"
    "IorQ89vSHy9wP9qP52g/M5V5dXvn7W9v9eNJy1nK5bH0J2I+f+WJx59w5LFo7M04tI+O58s9uW5H"
    "T08RHCfCgqV6r48i15e8n33pCgH0zK76/L0f+zN63y5R4c23P9i8a08q2YzGY5h74Z9z9iN5W5qT"
    "119xoS8+gG4Y5vJ4W96/fM8v39q6u9uJpQ1q8n0465xzn7jjR9defK7ve8j+oB6wU64eC037G7kR"
    "kO9a8s67q9LptM/e0D4t548X6H9xZddj73VpIhUOZ7n642lB5t61O35yxwNEiqE4zP7d/U0vD1i7"
    "27t/9Mtfv/vRtnRrqx0kR+fO2j/a1rRkxqhvXXeRjseLvn9Q/H8w+bL70Z5HfvvO4qMXxGMxP1jS"
    "Q4b8l6zYsfO9j7ZGo3Gh8lX0eN7c/963v9e7699968c/vvMR14lGIk5A94oL8n3/1vuu/8y5i46Y"
    "M9jfoz454x2l588b+uM7H02lU4Z9z8qG0dMmd/z59X8ai6f84rB2b0J2jG/6f9j76rC4jnTf9nT+"
    "nDO99tJ7l4gKghRBioJgwYoFxd67iUZjNImJSTSZGKMmxhRjT7H3qohKEVFAkN5L7/O3c3r/fxyY"
    "mTl9X6D393u/+/68Z8/s7uw8uzPrfcqz3331W+tXf/r717//5e9/2O02s1kD/eZ3dW2qR6r5f96b"
    "k/99+7//yVuvL18aEx4qT3G1/xW/q/2n9v++Q/1+1n98s91Q+i/N02dK/08p8z9Mpf8p96V9Q/3P"
    "lB0y/D/XUv/7Qvo/pZ590N8g9J865H/f7n+6v79R3/qP4H/f2n/rUP9z5f89hfpP1P98+d83+59K"
    "97/V53/vrf6n/v694/+f3vjf95l9wN/c4f+W0f/P9uPf2+V/3/t/q+zfO0f2H9n83y8jY8A0N/4J"
    "Rfw7Rfjf9n/mH1/f3v538P+7X2j+45f/o5/5x7/+/e/f/vZv//b3/2r9u/b/vqO/+5fV996s9Ddv"
    "4D9d0//3f+w/b5a25j+i898s4P+5+z+t8H9r3v95M+39/+iP345K//H8n3+k6J879Z/1/5n/G6bI"
    "X8OZf/X0f121f8s0+f/+b9q3D9n4D61/a83/+cH4/+mPf5b9T+vP7/O752/f2v889/9p7f/5B3q/"
    "70H/c3/q/3oP/u6q/6xR/8M1+//mL4348wD/28b9248p+6/4+Y8V+M/98z/4u/+w2f958f/m6T9Z"
    "9X++8+39D+8h/Q9N6f/3n/2b67874h9Nnv+4s/+Zgv65rZ+Ntv+3d5G1x1p9L/79R/5h63+e5X/b"
    "2X9b53/f8n/T3/89d9g/89f76/W3f4J/c/O322j9913/527/g7e2//v7q/97u/zvf9d/fJv9X9/f"
    "v67r//2N5P9P/a2t+e+V+f97P//H3n9f4//z9/7R8d/+7d/1P4y7X6H/P530//4R+c9v788/oP73"
    "7r8/5p+3/7fN/9nF/9P2X5X6f367P45G7//739v/zZ//l/o/485/95H538f8f7c//v/4/H/65L8f"
    "0f+0fv77rP+/m8R/f79/6tZ/9Nbfv8H9s+b+s5H8n4/+/3c7/u33r8D/X2/yfz37Z8v+f97l/z6W"
    "93/83T5P9X80g7+y6b+c9H88sP+50n9P7f91+z9b5f8y9L+Z5/8vL/6f+s/O9s+t/H8z9v+9fP//"
    "83X8l9f7P0T7PxvQ374N//Y2f6P5j574z9z9v/v/Z4L9v7v5r97w//4N5H8+2P891f+d7f/qLf/+"
    "d/5X67/fV/vfeL5/68/ff//v9v0/3+P//d7/j2v/w3//p/X/O3P816T84673P//9n5b6b5v9P46z"
    "/08/9t+P43+i2f/zQ/6/j7n/yU3497X6/+f5/r/9//eT8X/0N9///p2/3n+7i/8+Lv9d//9z8v5f"
    "n/J/h03/t4z+/9H+fw9j/9nI/7T9L8v/T5v/2/rfrdP/m1f/n7f/d03+5yP+e5j6r8n4n+b5b339"
    "T3/rf7e2/97/P872f9f//2n//82v/205+58u53+9vX9zV/q/1P+j6/+nHf/vXuj/1oX/d/1v/7//"
    "/9O//3/3R//rX//73//+/40//g/21D/kX4P/363/3v1/ezn/N6X/3/7t3/8A+f+w//rnf4b8n7b/"
    "W779+7//+8+R/+8h/x852n+L+X8j6//s7f929P/r9n/S918t//5Ovf//s+L/v5X/2X//8zf4b57/"
    "X6z/25n/27n+t8f/n13/v1rP/x34r+78fz37N8/6n9L2v2n3/8w4/00B/3n+f/0K/+4q+8/yfx8H"
    "/+y5P5X9/33+/e3P/wB5++M9q83gAAAAAElFTkSuQmCC"
)

NIVEL_CORES = {
    "graduacao": ("#EEB90E", "#14532D", "ESTUDANTE"),
    "pos": ("#1F6FA8", "#FFFFFF", "PÓS-GRADUAÇÃO"),
    "funcionario": ("#1F5C3F", "#D9F2E4", "FUNCIONÁRIO"),
}

BROKER_PUBLIC_URL = os.environ.get("BROKER_PUBLIC_URL", "https://wally-5yxw.onrender.com").rstrip("/")
WALLET_PUBLIC_URL = os.environ.get("WALLET_PUBLIC_URL", "https://wally.onrender.com").rstrip("/")


def garantir_diretorios_e_logo():
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    logo_path = os.path.join(UPLOADS_DIR, "wally_logo.png")
    if not os.path.exists(logo_path):
        with open(logo_path, "wb") as f:
            f.write(base64.b64decode(WALLY_LOGO_B64))


def migrar_banco_se_necessario(conn: sqlite3.Connection):
    cur = conn.cursor()
    cols = {row[1] for row in cur.execute("PRAGMA table_info(alunos)").fetchall()}
    if not cols:
        conn.close()
        from seed_db import criar_banco
        criar_banco()
        return

    alteracoes = [
        ("codigo_hce", "TEXT"),
        ("titulo", "TEXT NOT NULL DEFAULT 'ESTUDANTE'"),
        ("nivel", "TEXT NOT NULL DEFAULT 'graduacao'"),
        ("validade", "TEXT NOT NULL DEFAULT '2027-03-31'"),
        ("foto_url", "TEXT NOT NULL DEFAULT ''"),
        ("entrada", "TEXT NOT NULL DEFAULT '2023.2'"),
    ]
    for nome_col, definicao in alteracoes:
        if nome_col not in cols:
            cur.execute(f"ALTER TABLE alunos ADD COLUMN {nome_col} {definicao}")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS cartoes_invalidos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT UNIQUE NOT NULL,
            origem TEXT NOT NULL DEFAULT 'App Android',
            tentativas INTEGER NOT NULL DEFAULT 1,
            ultimo_registro TEXT NOT NULL
        )
    """)

    rows = cur.execute("SELECT token, uid_carteirinha, codigo_hce FROM alunos").fetchall()
    for token, uid_cart, hce in rows:
        if uid_cart and not hce:
            cur.execute(
                "UPDATE alunos SET codigo_hce = ? WHERE token = ?",
                (gerar_codigo_hce(uid_cart), token),
            )
    conn.commit()


def normalizar_uid(valor: Optional[str]) -> str:
    return (valor or "").strip().upper()


def gerar_codigo_hce(uid: str) -> str:
    limpo = re.sub(r"[^A-Z0-9]", "_", normalizar_uid(uid))
    return f"TOKEN_{limpo}" if limpo else f"TOKEN_{uuid.uuid4().hex[:8].upper()}"


def get_conn() -> sqlite3.Connection:
    garantir_diretorios_e_logo()
    if not os.path.exists(DB_PATH):
        from seed_db import criar_banco
        criar_banco()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    migrar_banco_se_necessario(conn)
    return conn


@asynccontextmanager
async def lifespan(_app: FastAPI):
    conn = get_conn()
    conn.close()
    yield


app = FastAPI(title="UFABC - SIGAA · Sistema Legado & Admin Wally", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs(UPLOADS_DIR, exist_ok=True)
app.mount("/fotos", StaticFiles(directory=UPLOADS_DIR), name="fotos")


def registrar_cartao_invalido(conn: sqlite3.Connection, uid: str, origem: str):
    uid_norm = normalizar_uid(uid)
    if not uid_norm:
        return
    agora = datetime.now().isoformat(timespec="seconds")
    existente = conn.execute(
        "SELECT id, tentativas FROM cartoes_invalidos WHERE UPPER(uid) = ?",
        (uid_norm,),
    ).fetchone()
    if existente:
        conn.execute(
            "UPDATE cartoes_invalidos SET tentativas = ?, origem = ?, ultimo_registro = ? WHERE id = ?",
            (existente["tentativas"] + 1, origem, agora, existente["id"]),
        )
    else:
        conn.execute(
            "INSERT INTO cartoes_invalidos (uid, origem, tentativas, ultimo_registro) VALUES (?, ?, 1, ?)",
            (uid_norm, origem, agora),
        )
    conn.commit()


def limpar_cartao_invalido(conn: sqlite3.Connection, uid: Optional[str]):
    uid_norm = normalizar_uid(uid)
    if uid_norm:
        conn.execute("DELETE FROM cartoes_invalidos WHERE UPPER(uid) = ?", (uid_norm,))


def buscar_por_uid_ou_hce(conn: sqlite3.Connection, identificador: str) -> Optional[sqlite3.Row]:
    norm = normalizar_uid(identificador)
    if not norm:
        return None
    return conn.execute(
        "SELECT * FROM alunos WHERE UPPER(uid_carteirinha) = ? OR UPPER(codigo_hce) = ?",
        (norm, norm),
    ).fetchone()


def inferir_nivel(titulo: str, nivel_informado: str = "") -> str:
    if nivel_informado in NIVEL_CORES:
        return nivel_informado
    t = (titulo or "").upper()
    if "FUNC" in t or "SERVIDOR" in t or "PROFESSOR" in t or "TÉCNICO" in t:
        return "funcionario"
    if "PÓS" in t or "POS" in t or "MESTRADO" in t or "DOUTORADO" in t:
        return "pos"
    return "graduacao"


def absoluto_url(request: Request, caminho: str) -> str:
    if not caminho:
        return ""
    if caminho.startswith("http://") or caminho.startswith("https://") or caminho.startswith("data:"):
        return caminho
    base = str(request.base_url).rstrip("/")
    return f"{base}{caminho if caminho.startswith('/') else '/' + caminho}"


def serializar_aluno(row: sqlite3.Row, request: Optional[Request] = None) -> dict:
    d = dict(row)
    nivel = inferir_nivel(d.get("titulo", ""), d.get("nivel", ""))
    cor_fundo, cor_texto, titulo_padrao = NIVEL_CORES[nivel]
    foto = d.get("foto_url") or ""
    logo = "/fotos/wally_logo.png"
    if request is not None:
        foto = absoluto_url(request, foto) if foto else ""
        logo = absoluto_url(request, logo)
    d["ra"] = d.get("token")
    d["uid_fisico"] = d.get("uid_carteirinha")
    d["nivel"] = nivel
    d["titulo"] = d.get("titulo") or titulo_padrao
    d["entrada"] = d.get("entrada") or "2023.2"
    d["cor_fundo"] = cor_fundo
    d["cor_texto"] = cor_texto
    d["foto_url_absoluta"] = foto
    d["logo_url_absoluta"] = logo
    return d


def resposta_vincular(aluno: sqlite3.Row, request: Request) -> dict:
    dados = serializar_aluno(aluno, request)
    return {
        "autorizado": True,
        "uid_fisico": dados["uid_carteirinha"],
        "codigo_hce": dados["codigo_hce"],
        "nome": dados["nome"],
        "matricula": dados["token"],
        "ra": dados["token"],
        "curso": dados["curso"],
        "turma": dados["turma"],
        "nivel": dados["nivel"],
        "entrada": dados["entrada"],
        "instituicao": "UFABC · SIGAA",
        "titulo": dados["titulo"],
        "validade": dados["validade"],
        "status": dados["status"],
        "recursos_autorizados": dados["recursos_autorizados"],
        "cor_fundo": dados["cor_fundo"],
        "cor_texto": dados["cor_texto"],
        "foto_url": dados["foto_url_absoluta"],
        "logo_url": dados["logo_url_absoluta"],
    }


async def salvar_foto_upload(foto: Optional[UploadFile], identificador: str) -> str:
    if not foto or not foto.filename:
        return ""
    ext = os.path.splitext(foto.filename)[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".png"
    slug = re.sub(r"[^A-Za-z0-9_-]", "_", identificador)
    nome_arquivo = f"{slug}_{uuid.uuid4().hex[:6]}{ext}"
    destino = os.path.join(UPLOADS_DIR, nome_arquivo)
    conteudo = await foto.read()
    if not conteudo:
        return ""
    with open(destino, "wb") as f:
        f.write(conteudo)
    return f"/fotos/{nome_arquivo}"


class StatusUpdate(BaseModel):
    status: str


class VincularRequest(BaseModel):
    uid_fisico: Optional[str] = None
    uid: Optional[str] = None


class WalletAssociarRaRequest(BaseModel):
    ra: str
    uid_fisico: str


class AssociarUidRequest(BaseModel):
    ra: str
    uid_fisico: str
    codigo_hce: Optional[str] = None
    status: Optional[str] = None


class DesvincularUidRequest(BaseModel):
    ra: str


class ScannerUidRequest(BaseModel):
    uid: str
    origem: str = "Scanner NFC Celular"


class AlunoEditRequest(BaseModel):
    nome: Optional[str] = None
    curso: Optional[str] = None
    turma: Optional[str] = None
    email: Optional[str] = None
    nivel: Optional[str] = None
    titulo: Optional[str] = None
    status: Optional[str] = None
    entrada: Optional[str] = None
    validade: Optional[str] = None
    uid_carteirinha: Optional[str] = None
    codigo_hce: Optional[str] = None


# --- 1. Rota mínima para o Broker (somente UID / HCE, nunca RA) ---

@app.get("/validar")
def validar(
    id: str = Query(..., description="UID físico ou código HCE (não aceita RA)"),
    recurso: str = Query("catraca_principal", description="Recurso sendo acessado"),
):
    token = normalizar_uid(id)
    conn = get_conn()
    try:
        row = buscar_por_uid_ou_hce(conn, token)
        if row is None:
            if conn.execute("SELECT 1 FROM alunos WHERE UPPER(token) = ?", (token,)).fetchone():
                return {"autorizado": False, "status_geral": "ra_nao_aceito_use_uid"}

            registrar_cartao_invalido(conn, token, "Catraca / Broker")
            return {"autorizado": False, "status_geral": "credencial_nao_encontrada"}

        recursos = row["recursos_autorizados"].split(",") if row["recursos_autorizados"] else []
        autorizado = (row["status"].lower() == "ativo") and (recurso in recursos)
        return {"autorizado": autorizado, "status_geral": row["status"]}
    finally:
        conn.close()


# --- 2. Rotas para o App Android e Wally Mobile Wallet ---

@app.post("/vincular")
def vincular_carteirinha(payload: VincularRequest, request: Request):
    uid = normalizar_uid(payload.uid_fisico or payload.uid)
    if not uid:
        return {"autorizado": False, "erro": "Informe o UID físico do cartão."}

    conn = get_conn()
    try:
        aluno = buscar_por_uid_ou_hce(conn, uid)
        if aluno is None:
            registrar_cartao_invalido(conn, uid, "Wallet / App")
            return {
                "autorizado": False,
                "nao_associado": True,
                "uid_fisico": uid,
                "erro": f"UID {uid} ainda não está associado a nenhum discente no SIGAA.",
            }

        status = (aluno["status"] or "").lower()
        if status != "ativo":
            return {
                "autorizado": False,
                "erro": f"Vínculo bloqueado no SIGAA (status: {status.upper()}).",
                "status": status,
                "nome": aluno["nome"],
                "matricula": aluno["token"],
            }

        if not aluno["codigo_hce"]:
            hce = gerar_codigo_hce(aluno["uid_carteirinha"] or uid)
            conn.execute("UPDATE alunos SET codigo_hce = ? WHERE token = ?", (hce, aluno["token"]))
            conn.commit()
            aluno = buscar_por_uid_ou_hce(conn, uid)

        return resposta_vincular(aluno, request)
    finally:
        conn.close()


@app.post("/api/wallet/associar-ra")
def wallet_associar_ra(payload: WalletAssociarRaRequest, request: Request):
    """
    Permite ao aluno, direto pela Wallet no celular, ler uma tag NFC física
    e associar esse UID ao seu RA existente no banco legado do SIGAA.
    """
    ra = payload.ra.strip()
    uid = normalizar_uid(payload.uid_fisico)
    if not ra or not uid:
        return {"autorizado": False, "erro": "Informe seu RA e aproxime/digite o UID do cartão."}

    conn = get_conn()
    try:
        aluno = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra,)).fetchone()
        if not aluno:
            return {"autorizado": False, "erro": f"RA {ra} não encontrado no sistema legado (SIGAA)."}

        if (aluno["status"] or "").lower() != "ativo":
            return {"autorizado": False, "erro": f"Seu vínculo no SIGAA está '{aluno['status'].upper()}'. Procure a secretaria."}

        conflito = conn.execute(
            "SELECT token, nome FROM alunos WHERE UPPER(uid_carteirinha) = ? AND token != ?",
            (uid, ra),
        ).fetchone()
        if conflito:
            return {"autorizado": False, "erro": f"Este cartão ({uid}) já pertence a outro discente."}

        hce = gerar_codigo_hce(uid)
        conn.execute(
            "UPDATE alunos SET uid_carteirinha = ?, codigo_hce = ? WHERE token = ?",
            (uid, hce, ra),
        )
        limpar_cartao_invalido(conn, uid)
        conn.commit()

        atualizado = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra,)).fetchone()
        return resposta_vincular(atualizado, request)
    finally:
        conn.close()


# --- 3. Rotas internas do sistema legado ---

@app.get("/interno/alunos")
def listar_alunos(request: Request):
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM alunos ORDER BY rowid ASC").fetchall()
        return {"total": len(rows), "alunos": [serializar_aluno(r, request) for r in rows]}
    finally:
        conn.close()


@app.get("/interno/aluno")
def visao_interna(id: str = Query(...)):
    conn = get_conn()
    try:
        norm = normalizar_uid(id)
        row = conn.execute(
            """
            SELECT * FROM alunos
            WHERE UPPER(token) = ? OR UPPER(uid_carteirinha) = ? OR UPPER(codigo_hce) = ?
            """,
            (norm, norm, norm),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Aluno não encontrado")
        return dict(row)
    finally:
        conn.close()


@app.patch("/interno/aluno/{token}/status")
def atualizar_status(token: str, body: StatusUpdate):
    novo_status = body.status.strip().lower()
    recursos = "catraca_principal,biblioteca,refeitorio" if novo_status == "ativo" else ""
    norm = normalizar_uid(token)

    conn = get_conn()
    try:
        cur = conn.execute(
            """
            UPDATE alunos SET status = ?, recursos_autorizados = ?
            WHERE UPPER(token) = ? OR UPPER(uid_carteirinha) = ? OR UPPER(codigo_hce) = ?
            """,
            (novo_status, recursos, norm, norm, norm),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Aluno não encontrado")
        return {"token": token, "status": novo_status, "acesso_liberado": novo_status == "ativo"}
    finally:
        conn.close()


# --- 4. Rotas Admin / Banco Alterável / Scanner NFC ---

@app.get("/api/admin/painel")
def api_admin_painel(request: Request):
    conn = get_conn()
    try:
        alunos = conn.execute("SELECT * FROM alunos ORDER BY rowid ASC").fetchall()
        invalidos = conn.execute(
            "SELECT * FROM cartoes_invalidos ORDER BY ultimo_registro DESC LIMIT 25"
        ).fetchall()
        return {
            "alunos": [serializar_aluno(a, request) for a in alunos],
            "cartoes_invalidos": [dict(c) for c in invalidos],
        }
    finally:
        conn.close()


@app.post("/api/admin/scanner")
def api_registrar_scanner(payload: ScannerUidRequest, request: Request):
    """Recebe uma leitura de scanner NFC do celular e disponibiliza no painel SIGAA."""
    uid = normalizar_uid(payload.uid)
    if not uid:
        raise HTTPException(status_code=400, detail="UID inválido.")
    conn = get_conn()
    try:
        aluno = buscar_por_uid_ou_hce(conn, uid)
        if aluno:
            return {"ok": True, "ja_associado": True, "aluno": serializar_aluno(aluno, request)}
        registrar_cartao_invalido(conn, uid, payload.origem)
        return {"ok": True, "ja_associado": False, "uid": uid}
    finally:
        conn.close()


@app.post("/api/admin/associar-uid")
def api_associar_uid(payload: AssociarUidRequest, request: Request):
    ra = payload.ra.strip()
    uid = normalizar_uid(payload.uid_fisico)
    if not ra or not uid:
        raise HTTPException(status_code=400, detail="RA e UID físico são obrigatórios.")
    codigo_hce = normalizar_uid(payload.codigo_hce) if payload.codigo_hce else gerar_codigo_hce(uid)

    conn = get_conn()
    try:
        aluno = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra,)).fetchone()
        if not aluno:
            raise HTTPException(status_code=404, detail=f"Aluno com RA {ra} não encontrado.")

        conflito = conn.execute(
            "SELECT token, nome FROM alunos WHERE (UPPER(uid_carteirinha) = ? OR UPPER(codigo_hce) = ?) AND token != ?",
            (uid, codigo_hce, ra),
        ).fetchone()
        if conflito:
            raise HTTPException(
                status_code=409,
                detail=f"UID/HCE já associado a {conflito['nome']} (RA {conflito['token']}).",
            )

        novo_status = (payload.status or aluno["status"] or "ativo").strip().lower()
        recursos = (
            "catraca_principal,biblioteca,refeitorio"
            if novo_status == "ativo" and not aluno["recursos_autorizados"]
            else ("" if novo_status != "ativo" else aluno["recursos_autorizados"])
        )

        conn.execute(
            """
            UPDATE alunos
            SET uid_carteirinha = ?, codigo_hce = ?, status = ?, recursos_autorizados = ?
            WHERE token = ?
            """,
            (uid, codigo_hce, novo_status, recursos, ra),
        )
        limpar_cartao_invalido(conn, uid)
        conn.commit()
        atualizado = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra,)).fetchone()
        return {"ok": True, "aluno": serializar_aluno(atualizado, request)}
    finally:
        conn.close()


@app.put("/api/admin/aluno/{ra}")
def api_editar_aluno(ra: str, payload: AlunoEditRequest, request: Request):
    """Permite editar livremente os dados do aluno no banco legado."""
    ra_limpo = ra.strip()
    conn = get_conn()
    try:
        atual = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra_limpo,)).fetchone()
        if not atual:
            raise HTTPException(status_code=404, detail="Aluno não encontrado.")

        novo_uid = normalizar_uid(payload.uid_carteirinha) if payload.uid_carteirinha is not None else atual["uid_carteirinha"]
        if novo_uid == "":
            novo_uid = None
        novo_hce = normalizar_uid(payload.codigo_hce) if payload.codigo_hce is not None else atual["codigo_hce"]
        if novo_uid and not novo_hce:
            novo_hce = gerar_codigo_hce(novo_uid)
        if novo_uid is None:
            novo_hce = None

        if novo_uid:
            conflito = conn.execute(
                "SELECT token, nome FROM alunos WHERE UPPER(uid_carteirinha) = ? AND token != ?",
                (novo_uid, ra_limpo),
            ).fetchone()
            if conflito:
                raise HTTPException(status_code=409, detail=f"UID já pertence a {conflito['nome']}.")

        novo_status = (payload.status or atual["status"] or "ativo").strip().lower()
        recursos = "catraca_principal,biblioteca,refeitorio" if novo_status == "ativo" else ""
        novo_titulo = (payload.titulo or atual["titulo"] or "ESTUDANTE").strip().upper()
        novo_nivel = inferir_nivel(novo_titulo, payload.nivel or atual["nivel"] or "")

        conn.execute(
            """
            UPDATE alunos
            SET nome = ?, curso = ?, turma = ?, email = ?, nivel = ?, titulo = ?,
                status = ?, recursos_autorizados = ?, entrada = ?, validade = ?,
                uid_carteirinha = ?, codigo_hce = ?
            WHERE token = ?
            """,
            (
                (payload.nome or atual["nome"]).strip().upper(),
                (payload.curso or atual["curso"]).strip(),
                (payload.turma or atual["turma"]).strip(),
                (payload.email or atual["email"]).strip(),
                novo_nivel,
                novo_titulo,
                novo_status,
                recursos,
                (payload.entrada or atual["entrada"] or "2023.2").strip(),
                (payload.validade or atual["validade"] or "2027-03-31").strip(),
                novo_uid,
                novo_hce,
                ra_limpo,
            ),
        )
        if novo_uid:
            limpar_cartao_invalido(conn, novo_uid)
        conn.commit()
        atualizado = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra_limpo,)).fetchone()
        return {"ok": True, "aluno": serializar_aluno(atualizado, request)}
    finally:
        conn.close()


@app.post("/api/admin/desvincular-uid")
def api_desvincular_uid(payload: DesvincularUidRequest):
    ra = payload.ra.strip()
    conn = get_conn()
    try:
        cur = conn.execute(
            "UPDATE alunos SET uid_carteirinha = NULL, codigo_hce = NULL WHERE token = ?",
            (ra,),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Aluno não encontrado.")
        return {"ok": True, "ra": ra}
    finally:
        conn.close()


@app.delete("/api/admin/aluno/{ra}")
def api_remover_aluno(ra: str):
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM alunos WHERE token = ?", (ra.strip(),))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Aluno não encontrado.")
        return {"ok": True, "ra": ra}
    finally:
        conn.close()


@app.post("/api/admin/reset-db")
def api_reset_db():
    from seed_db import criar_banco
    criar_banco()
    return {"ok": True}


@app.post("/admin/adicionar")
async def admin_adicionar(
    request: Request,
    uid: str = Form(""),
    nome: str = Form(...),
    titulo: str = Form("ESTUDANTE"),
    curso: str = Form("CIÊNCIA E TECNOLOGIA/PROGRAD"),
    matricula: str = Form(""),
    codigo_hce: str = Form(""),
    nivel: str = Form(""),
    status: str = Form("ativo"),
    turma: str = Form("TDB2ESMA002-23SA"),
    entrada: str = Form("2023.2"),
    foto: Optional[UploadFile] = File(None),
):
    uid_norm = normalizar_uid(uid) or None
    nome_norm = nome.strip().upper()
    ra = matricula.strip() or f"EXT-{uid_norm or uuid.uuid4().hex[:6].upper()}"
    hce_norm = (
        normalizar_uid(codigo_hce)
        if codigo_hce.strip()
        else (gerar_codigo_hce(uid_norm) if uid_norm else None)
    )
    nivel_final = inferir_nivel(titulo, nivel)
    status_final = status.strip().lower() if status.strip().lower() in {"ativo", "inadimplente", "trancado"} else "ativo"
    foto_salva = await salvar_foto_upload(foto, ra)

    conn = get_conn()
    try:
        existente_ra = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra,)).fetchone()
        if uid_norm:
            conflito_uid = conn.execute(
                "SELECT token FROM alunos WHERE UPPER(uid_carteirinha) = ? AND token != ?",
                (uid_norm, ra),
            ).fetchone()
            if conflito_uid:
                conn.execute(
                    "UPDATE alunos SET uid_carteirinha = NULL, codigo_hce = NULL WHERE token = ?",
                    (conflito_uid["token"],),
                )

        recursos = "catraca_principal,biblioteca,refeitorio" if status_final == "ativo" else ""
        if existente_ra:
            foto_final = foto_salva or existente_ra["foto_url"]
            conn.execute(
                """
                UPDATE alunos
                SET uid_carteirinha = ?, codigo_hce = ?, nome = ?, curso = ?, turma = ?,
                    entrada = ?, status = ?, recursos_autorizados = ?, titulo = ?,
                    nivel = ?, foto_url = ?
                WHERE token = ?
                """,
                (
                    uid_norm, hce_norm, nome_norm,
                    curso.strip() or existente_ra["curso"],
                    turma.strip() or existente_ra["turma"],
                    entrada.strip() or existente_ra["entrada"],
                    status_final, recursos,
                    titulo.strip().upper() or existente_ra["titulo"],
                    nivel_final, foto_final, ra,
                ),
            )
        else:
            primeiro = nome_norm.split()[0].lower() if nome_norm else "aluno"
            conn.execute(
                """
                INSERT INTO alunos (
                    token, uid_carteirinha, codigo_hce, nome, cpf, email, turma,
                    curso, status, recursos_autorizados, titulo, nivel, validade,
                    foto_url, entrada
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ra, uid_norm, hce_norm, nome_norm, "000.000.000-00",
                    f"{primeiro}.{ra.lower()}@aluno.ufabc.edu.br",
                    turma.strip() or "TDB2ESMA002-23SA",
                    curso.strip() or "CIÊNCIA E TECNOLOGIA/PROGRAD",
                    status_final, recursos, titulo.strip().upper() or "ESTUDANTE",
                    nivel_final, "2027-03-31", foto_salva,
                    entrada.strip() or "2023.2",
                ),
            )

        if uid_norm:
            limpar_cartao_invalido(conn, uid_norm)
        conn.commit()

        if "application/json" in (request.headers.get("accept") or ""):
            row = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra,)).fetchone()
            return JSONResponse({"ok": True, "aluno": serializar_aluno(row, request)})
        return RedirectResponse(url="/admin", status_code=303)
    finally:
        conn.close()


@app.post("/admin/remover/{uid}")
def admin_remover_por_uid(uid: str, request: Request):
    uid_norm = normalizar_uid(uid)
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE alunos SET uid_carteirinha = NULL, codigo_hce = NULL WHERE UPPER(uid_carteirinha) = ?",
            (uid_norm,),
        )
        conn.commit()
        if "application/json" in (request.headers.get("accept") or ""):
            return JSONResponse({"ok": True, "uid": uid_norm})
        return RedirectResponse(url="/admin", status_code=303)
    finally:
        conn.close()


# --- 5. Portal SIGAA Oficial (Visual UFABC-SIGAA + Scanner NFC + Banco Alterável) ---

def render_sigaa_html() -> str:
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>UFABC - SIGAA - Sistema Integrado de Gestão de Atividades Acadêmicas</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: #F3F4F6;
    color: #222;
    font-family: Verdana, Arial, Helvetica, sans-serif;
    font-size: 11px;
  }}
  a {{ color: #003399; text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  .sigaa-shell {{
    max-width: 1060px;
    margin: 0 auto;
    background: #FFFFFF;
    border-left: 1px solid #C8D2E3;
    border-right: 1px solid #C8D2E3;
    min-height: 100vh;
  }}
  /* Barra superior azul escura idêntica ao SIGAA */
  .sigaa-topbar {{
    background: linear-gradient(180deg, #404E82 0%, #2F3C6E 100%);
    color: #FFFFFF;
    padding: 5px 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
    border-bottom: 2px solid #D9B343;
  }}
  .sigaa-topbar .brand {{ font-size: 12px; font-weight: bold; letter-spacing: 0.2px; }}
  .sigaa-topbar .brand .gold {{ color: #F5C542; }}
  .sigaa-topbar .tools {{ font-size: 10.5px; color: #E5E9F5; display: flex; gap: 10px; align-items: center; }}
  .sigaa-topbar .tools a {{ color: #FFFFFF; font-weight: bold; }}

  /* Sub-cabeçalho azul claro */
  .sigaa-subbar {{
    background: #C4D2EB;
    border-bottom: 1px solid #9EB2D6;
    padding: 6px 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
  }}
  .sigaa-user-meta b {{ font-size: 11.5px; color: #1B2A4A; }}
  .sigaa-user-meta .unit {{ font-size: 10.5px; color: #334; margin-top: 2px; }}
  .sigaa-shortcuts {{
    display: grid;
    grid-template-columns: repeat(3, auto);
    gap: 3px 14px;
    font-size: 10.5px;
  }}
  .sigaa-shortcuts a, .sigaa-shortcuts button {{
    background: none; border: 0; padding: 0; cursor: pointer;
    color: #1B3B7A; font-family: inherit; font-size: 10.5px; text-align: left;
  }}
  .sigaa-shortcuts a:hover, .sigaa-shortcuts button:hover {{ text-decoration: underline; }}

  /* Barra de módulos */
  .sigaa-modules {{
    background: #EFF3FA;
    border-bottom: 1px solid #B9C7DF;
    padding: 4px 10px;
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }}
  .mod-btn {{
    background: transparent;
    border: 1px solid transparent;
    padding: 4px 9px;
    font-family: inherit;
    font-size: 11px;
    font-weight: bold;
    color: #294170;
    cursor: pointer;
    border-radius: 3px;
  }}
  .mod-btn:hover, .mod-btn.active {{
    background: #FFFFFF;
    border-color: #9FB2D3;
    color: #002D72;
  }}

  /* Corpo principal 2 colunas */
  .sigaa-body {{
    display: grid;
    grid-template-columns: minmax(0, 1fr) 265px;
    gap: 14px;
    padding: 12px;
  }}
  @media (max-width: 820px) {{
    .sigaa-body {{ grid-template-columns: 1fr; }}
  }}
  .sigaa-box {{
    border: 1px solid #C8D3E6;
    background: #FFFFFF;
    margin-bottom: 12px;
  }}
  .sigaa-box-hd {{
    background: linear-gradient(180deg, #D9E4F5 0%, #C4D4EE 100%);
    color: #274073;
    font-weight: bold;
    font-size: 11.5px;
    padding: 5px 8px;
    border-bottom: 1px solid #B0C1DF;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
  }}
  .sigaa-box-bd {{ padding: 8px; }}

  /* Tabela padrão SIGAA */
  table.sigaa-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 11px;
  }}
  table.sigaa-table th {{
    background: #D8E2F3;
    color: #223866;
    text-align: left;
    padding: 5px 6px;
    border-bottom: 1px solid #B5C5E0;
    font-weight: bold;
  }}
  table.sigaa-table td {{
    padding: 5px 6px;
    border-bottom: 1px solid #E3E8F2;
    vertical-align: middle;
  }}
  table.sigaa-table tr:nth-child(even) td {{ background: #F4F7FC; }}
  table.sigaa-table tr.selected td {{ background: #FFF8DC !important; }}

  /* Painel direito (Perfil + Dados Institucionais) */
  .sigaa-sidebar {{
    background: #E4ECF7;
    border: 1px solid #C2D0E8;
    padding: 8px;
  }}
  .sigaa-side-links {{
    background: #EFF4FB;
    border: 1px solid #CBD7EB;
    padding: 6px 8px;
    margin-bottom: 8px;
    display: grid;
    gap: 5px;
    text-align: right;
  }}
  .sigaa-side-links a {{ font-weight: bold; color: #1E3E7A; }}
  .sigaa-profile-card {{
    display: grid;
    grid-template-columns: 1fr 78px;
    gap: 8px;
    align-items: start;
    background: #FFFFFF;
    border: 1px solid #C8D3E6;
    padding: 8px;
    margin-bottom: 8px;
  }}
  .sigaa-photo {{
    width: 78px;
    height: 96px;
    background: #DCE4F2;
    border: 1px solid #AAB8D0;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    color: #556;
    font-size: 10px;
    text-align: center;
  }}
  .sigaa-photo img {{ width: 100%; height: 100%; object-fit: cover; }}
  .dados-inst {{
    background: #FFFFFF;
    border: 1px solid #C8D3E6;
    padding: 8px;
  }}
  .dados-inst h4 {{
    margin: 0 0 6px;
    text-align: center;
    color: #2A4375;
    border-bottom: 1px solid #D5E0F0;
    padding-bottom: 4px;
    font-size: 11.5px;
  }}
  .dados-grid {{
    display: grid;
    grid-template-columns: 74px 1fr;
    gap: 4px 6px;
    font-size: 10.5px;
  }}
  .dados-grid .k {{ font-weight: bold; color: #333; }}

  /* Controles de edição / Scanner NFC */
  .form-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
    gap: 8px;
  }}
  label.fld {{
    display: flex;
    flex-direction: column;
    gap: 3px;
    font-weight: bold;
    color: #2B4270;
    font-size: 10.5px;
  }}
  input.s-in, select.s-in {{
    padding: 6px 8px;
    border: 1px solid #9EB2D3;
    border-radius: 3px;
    font-family: inherit;
    font-size: 11.5px;
    background: #FFF;
  }}
  .btn-sigaa {{
    background: linear-gradient(180deg, #4E67A3 0%, #374B7D 100%);
    color: #FFF;
    border: 1px solid #2A3B63;
    padding: 6px 12px;
    border-radius: 3px;
    font-family: inherit;
    font-size: 11px;
    font-weight: bold;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    text-decoration: none;
  }}
  .btn-sigaa.nfc {{
    background: linear-gradient(180deg, #1E7E54 0%, #135D3C 100%);
    border-color: #0E472D;
    font-size: 12px;
    padding: 8px 14px;
  }}
  .btn-sigaa.warn {{
    background: linear-gradient(180deg, #C74B3F 0%, #9E3026 100%);
    border-color: #7A2118;
  }}
  .btn-sigaa.light {{
    background: #EFF3FA;
    color: #1B3B7A;
    border-color: #9FB2D3;
  }}
  .chip-uid {{
    background: #FFF3D6;
    border: 1px solid #D9B343;
    color: #5C3D00;
    padding: 4px 9px;
    border-radius: 99px;
    font-weight: bold;
    font-size: 11px;
    cursor: pointer;
    margin: 2px 4px 2px 0;
  }}
  .pill-st {{
    display: inline-block;
    padding: 2px 7px;
    border-radius: 99px;
    font-weight: bold;
    font-size: 10px;
  }}
  .pill-st.ativo {{ background: #DDF3EE; color: #0B5149; }}
  .pill-st.inadimplente {{ background: #FFF3CD; color: #7C5200; }}
  .pill-st.trancado {{ background: #FBE4DC; color: #8A2F12; }}
  #sigaa-alert {{
    display: none;
    padding: 8px 10px;
    margin-bottom: 10px;
    border: 1px solid #96B5E3;
    background: #EBF3FF;
    color: #163A70;
    font-weight: bold;
  }}
  #sigaa-alert.show {{ display: block; }}
  .wallet-qr-box {{
    display: none;
    margin-top: 8px;
    padding: 8px;
    background: #FFFFFF;
    border: 1px solid #B0C1DF;
    text-align: center;
  }}
  .wallet-qr-box.open {{ display: block; }}
  code {{ font-family: Consolas, monospace; background: #EEF2F8; padding: 1px 4px; border-radius: 3px; }}
</style>
</head>
<body>
<div class="sigaa-shell">
  <!-- Barra superior SIGAA -->
  <div class="sigaa-topbar">
    <div class="brand"><span class="gold">UFABC - SIGAA -</span> Sistema Integrado de Gestão de Atividades Acadêmicas</div>
    <div class="tools">
      <span>A+ A-</span> |
      <span>Tempo de Sessão: <strong id="sessao-timer">00:19</strong></span> |
      <a href="#admin-uid">SAIR</a>
    </div>
  </div>

  <!-- Sub-cabeçalho -->
  <div class="sigaa-subbar">
    <div class="sigaa-user-meta">
      <div><b id="top-nome">ALISON VIANA DIAS</b> · <a href="#discentes" onclick="focarDiscentes()">Alterar vínculo</a></div>
      <div class="unit">PRÓ-REITORIA DE GRADUAÇÃO (11.01.05) &nbsp;|&nbsp; Período atual: <strong>2026.3</strong></div>
    </div>
    <div class="sigaa-shortcuts">
      <a href="#admin-uid">🗂️ Módulos</a>
      <a href="#scanner-nfc">📡 Scanner NFC</a>
      <a href="#discentes">🎓 Banco Discentes</a>
      <a href="#novo-usuario">➕ Cad. Usuário</a>
      <a href="#logs-broker">🔐 Logs Catraca</a>
      <a id="link-wallet-top" href="{html.escape(WALLET_PUBLIC_URL)}/wally.html" target="_blank">🪪 Abrir Wallet Wally</a>
    </div>
  </div>

  <!-- Menu de módulos -->
  <div class="sigaa-modules">
    <button type="button" class="mod-btn active" onclick="scrollToId('turmas-box')">📚 Ensino</button>
    <button type="button" class="mod-btn" onclick="scrollToId('scanner-nfc')">📡 Scanner NFC (Celular)</button>
    <button type="button" class="mod-btn" onclick="scrollToId('admin-uid')">🔗 Associar UID ↔ RA</button>
    <button type="button" class="mod-btn" onclick="scrollToId('novo-usuario')">👤 Cadastrar / Editar</button>
    <button type="button" class="mod-btn" onclick="scrollToId('discentes')">🗄️ Banco Legado</button>
    <button type="button" class="mod-btn" onclick="scrollToId('logs-broker')">🚪 Acessos Catraca</button>
  </div>

  <div class="sigaa-body">
    <!-- COLUNA PRINCIPAL ESQUERDA -->
    <div>
      <div id="sigaa-alert"></div>

      <!-- Notícias / Aviso -->
      <div class="sigaa-box">
        <div class="sigaa-box-hd"><span>Últimas Notícias &amp; Integração Catraca</span></div>
        <div class="sigaa-box-bd" style="color:#444">
          Sistema legado integrado ao <strong>Wally Wallet</strong> e ao <strong>Broker LGPD</strong>.
          A liberação da catraca física utiliza exclusivamente o <strong>UID do cartão / Código HCE</strong> associado ao discente (nunca o RA).
        </div>
      </div>

      <!-- SCANNER NFC + CARTÕES INVÁLIDOS RECENTES -->
      <div class="sigaa-box" id="scanner-nfc">
        <div class="sigaa-box-hd">
          <span>📡 Scanner NFC pelo Celular &amp; Leituras Recentes</span>
          <button type="button" class="btn-sigaa light" onclick="carregarPainel()">↻ Atualizar leituras</button>
        </div>
        <div class="sigaa-box-bd">
          <p style="margin:0 0 8px;color:#334">
            Abra esta página no navegador do celular e toque em <strong>Escanear Cartão NFC</strong> para capturar o UID físico diretamente para o formulário,
            ou clique em um dos cartões lidos recentemente pelo App Android / Wallet / Catraca:
          </p>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px">
            <button type="button" class="btn-sigaa nfc" id="btn-scan-nfc">📡 Escanear Cartão NFC no Celular</button>
            <input class="s-in" id="manual-scan-uid" placeholder="Ou simular leitura UID (ex: A1B2C3D4)" style="width:220px">
            <button type="button" class="btn-sigaa light" onclick="simularLeituraScanner()">Registrar Leitura</button>
          </div>
          <div><strong>Cartões não vinculados recentes (clique para preencher):</strong></div>
          <div id="invalid-chips" style="margin-top:5px">Carregando...</div>
        </div>
      </div>

      <!-- ASSOCIAR UID AO ALUNO (POR RA) -->
      <div class="sigaa-box" id="admin-uid">
        <div class="sigaa-box-hd"><span>🔗 Associar UID Físico ao Discente (Substitui o RA na Catraca)</span></div>
        <div class="sigaa-box-bd">
          <div class="form-grid">
            <label class="fld" style="grid-column:1/-1">Discente no Banco Legado (RA)
              <select class="s-in" id="assoc-ra"></select>
            </label>
            <label class="fld">UID do Cartão Físico *
              <input class="s-in" id="assoc-uid" placeholder="Ex: 536BCD0D ou EE7FC0F7">
            </label>
            <label class="fld">Código HCE (automático se vazio)
              <input class="s-in" id="assoc-hce" placeholder="Ex: TOKEN_536BCD0D">
            </label>
            <label class="fld">Status do Vínculo
              <select class="s-in" id="assoc-status">
                <option value="">Manter atual</option>
                <option value="ativo">ATIVO</option>
                <option value="inadimplente">INADIMPLENTE</option>
                <option value="trancado">TRANCADO</option>
              </select>
            </label>
          </div>
          <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" class="btn-sigaa" id="btn-assoc">💾 Associar UID ao Aluno</button>
          </div>
        </div>
      </div>

      <!-- CADASTRAR / EDITAR ALUNO NO BANCO LEGADO -->
      <div class="sigaa-box" id="novo-usuario">
        <div class="sigaa-box-hd"><span>👤 Banco de Dados Alterável — Cadastrar / Atualizar Discente</span></div>
        <div class="sigaa-box-bd">
          <form id="form-add" class="form-grid">
            <label class="fld">Matrícula (RA) *<input class="s-in" name="matricula" id="new-ra" required placeholder="Ex: 11202500000"></label>
            <label class="fld">Nome Completo *<input class="s-in" name="nome" id="new-nome" required placeholder="Ex: Maria Silva"></label>
            <label class="fld">UID Físico (opcional)<input class="s-in" name="uid" id="new-uid" placeholder="Ex: 536BCD0D"></label>
            <label class="fld">Código HCE (opcional)<input class="s-in" name="codigo_hce" id="new-hce" placeholder="Automático se vazio"></label>
            <label class="fld">Curso / Cargo<input class="s-in" name="curso" id="new-curso" value="CIÊNCIA E TECNOLOGIA/PROGRAD"></label>
            <label class="fld">Turma<input class="s-in" name="turma" id="new-turma" value="TDB2ESMA002-23SA"></label>
            <label class="fld">Título<input class="s-in" name="titulo" id="new-titulo" value="ESTUDANTE"></label>
            <label class="fld">Nível
              <select class="s-in" name="nivel" id="new-nivel">
                <option value="graduacao">Graduação</option>
                <option value="pos">Pós-graduação</option>
                <option value="funcionario">Funcionário</option>
              </select>
            </label>
            <label class="fld">Entrada<input class="s-in" name="entrada" id="new-entrada" value="2024.2"></label>
            <label class="fld">Status
              <select class="s-in" name="status" id="new-status">
                <option value="ativo">ATIVO</option>
                <option value="inadimplente">INADIMPLENTE</option>
                <option value="trancado">TRANCADO</option>
              </select>
            </label>
            <label class="fld" style="grid-column:1/-1">Foto do Discente (.jpg, .png, .webp)
              <input class="s-in" type="file" name="foto" accept=".jpg,.jpeg,.png,.webp">
            </label>
            <div style="grid-column:1/-1;display:flex;gap:8px;flex-wrap:wrap">
              <button type="submit" class="btn-sigaa">💾 Salvar no Banco Legado</button>
              <button type="button" class="btn-sigaa light" onclick="preencherFormComSelecionado()">✏️ Carregar Discente Selecionado para Editar</button>
            </div>
          </form>
        </div>
      </div>

      <!-- TABELA DE DISCENTES ALTERÁVEL -->
      <div class="sigaa-box" id="discentes">
        <div class="sigaa-box-hd">
          <span>🗄️ Discentes Cadastrados no Sistema Legado (<span id="count-alunos">0</span>)</span>
          <button type="button" class="btn-sigaa light" onclick="carregarPainel()">↻ Recarregar</button>
        </div>
        <div class="sigaa-box-bd" style="overflow-x:auto;padding:0">
          <table class="sigaa-table">
            <thead>
              <tr>
                <th>Nome</th>
                <th>RA (Interno)</th>
                <th>UID Físico</th>
                <th>Token HCE</th>
                <th>Status</th>
                <th>Catraca</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody id="alunos-tbody"></tbody>
          </table>
        </div>
      </div>

      <!-- TURMAS DO PERÍODO (VISUAL SIGAA) -->
      <div class="sigaa-box" id="turmas-box">
        <div class="sigaa-box-hd"><span>TURMAS DO PERÍODO</span><span>2026.3</span></div>
        <div class="sigaa-box-bd" style="overflow-x:auto;padding:0">
          <table class="sigaa-table">
            <thead>
              <tr><th>Componente Curricular</th><th>Local</th><th>Horário</th></tr>
            </thead>
            <tbody>
              <tr><td><a href="#discentes">CUSTOS</a></td><td>Campus S.B.C. | Bloco ALFA | Sala A1-S205-SB</td><td>4M12 6M1234</td></tr>
              <tr><td><a href="#discentes">ENGENHARIA ECONÔMICA</a></td><td>Campus S.A. | Bloco A | Sala S-311-1</td><td>3M12 5M34</td></tr>
              <tr><td><a href="#discentes">FENÔMENOS MECÂNICOS</a></td><td>Campus S.B.C. | Bloco ALFA | Sala A1-S202-SB</td><td>2M12 2M34 5M12</td></tr>
              <tr><td><a href="#discentes">INOVAÇÕES PARA ENGENHARIA</a></td><td>Campus S.A. | Bloco A | Lab. 504-1</td><td>4M34</td></tr>
              <tr><td><a href="#discentes">PRINCÍPIOS DE ADMINISTRAÇÃO</a></td><td>Campus S.A. | Bloco A | Sala S-206-0</td><td>3M34</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- LOGS DO BROKER EM TEMPO REAL -->
      <div class="sigaa-box" id="logs-broker">
        <div class="sigaa-box-hd">
          <span>🚪 MINHAS ATIVIDADES — Últimos Acessos na Catraca (Broker LGPD)</span>
          <button type="button" class="btn-sigaa light" onclick="carregarLogsBroker()">↻ Atualizar Logs</button>
        </div>
        <div class="sigaa-box-bd" style="overflow-x:auto;padding:0">
          <table class="sigaa-table">
            <thead>
              <tr><th>Data / Hora</th><th>Recurso</th><th>Token (UID / HCE)</th><th>Decisão</th><th>Motivo</th></tr>
            </thead>
            <tbody id="logs-tbody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- BARRA LATERAL DIREITA (PERFIL & DADOS INSTITUCIONAIS) -->
    <aside class="sigaa-sidebar">
      <div class="sigaa-side-links">
        <a href="#scanner-nfc">📡 Ler UID com Scanner do Celular</a>
        <a href="#novo-usuario" onclick="preencherFormComSelecionado()">🖼️ Atualizar Foto e Perfil</a>
        <a id="side-wallet-link" href="{html.escape(WALLET_PUBLIC_URL)}/wally.html" target="_blank">🪪 Abrir Wallet do Usuário</a>
        <a href="{html.escape(WALLET_PUBLIC_URL)}/demo_broker.html" target="_blank">🔐 Simulador Catraca / LGPD</a>
      </div>

      <div class="sigaa-profile-card">
        <div>
          <div style="font-weight:bold;color:#1B3B7A;margin-bottom:6px" id="sb-nome">—</div>
          <div style="font-size:10px;color:#556">Clique em um discente na tabela para visualizar/emitir sua carteirinha.</div>
        </div>
        <div class="sigaa-photo" id="sb-photo">Sem foto</div>
      </div>

      <div class="dados-inst">
        <h4>Dados Institucionais</h4>
        <div class="dados-grid">
          <div class="k">Matrícula:</div><div id="sb-ra">—</div>
          <div class="k">Curso:</div><div id="sb-curso">—</div>
          <div class="k">Nível:</div><div id="sb-nivel">—</div>
          <div class="k">Status:</div><div id="sb-status">—</div>
          <div class="k">E-Mail:</div><div id="sb-email" style="word-break:break-all">—</div>
          <div class="k">Entrada:</div><div id="sb-entrada">—</div>
          <div class="k">UID Cartão:</div><div><code id="sb-uid">—</code></div>
          <div class="k">Token HCE:</div><div><code id="sb-hce">—</code></div>
        </div>
        <div style="margin-top:10px;display:grid;gap:6px">
          <label class="fld">URL do Site Wallet (Usuário)
            <input class="s-in" id="wallet-base-url" value="{html.escape(WALLET_PUBLIC_URL)}">
          </label>
          <button type="button" class="btn-sigaa" id="btn-emitir-wallet">🪪 Emitir / Copiar para Wallet</button>
        </div>
        <div class="wallet-qr-box" id="wallet-qr-box">
          <div id="wallet-qr"></div>
          <div style="margin-top:6px"><a id="wallet-direct-link" href="#" target="_blank" style="font-weight:bold">Abrir Carteirinha no Celular →</a></div>
        </div>
      </div>
    </aside>
  </div>
</div>

<script>
const BROKER_URL = '{html.escape(BROKER_PUBLIC_URL)}';
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, m => ({{ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' }}[m]));

let alunos = [];
let invalidos = [];
let selectedRa = null;

function alertSigaa(msg) {{
  const el = $('#sigaa-alert');
  el.textContent = msg;
  el.classList.add('show');
}}

function scrollToId(id) {{
  const el = document.getElementById(id);
  if (el) el.scrollIntoView({{ behavior: 'smooth' }});
}}
function focarDiscentes() {{ scrollToId('discentes'); }}

const qrSvg = s => {{
  let h = 2166136261; for (const ch of s) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  const R = () => {{ h = Math.imul(h ^ h >>> 15, 2246822507); h ^= h >>> 13; return (h >>> 0) / 4294967296; }}, N = 25;
  let d = '';
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {{
    let on;
    if (x < 7 && y < 7 || x > N - 8 && y < 7 || x < 7 && y > N - 8) {{
      const u = x < 7 ? x : x - (N - 7), v = y < 7 ? y : y - (N - 7);
      on = u === 0 || u === 6 || v === 0 || v === 6 || (u > 1 && u < 5 && v > 1 && v < 5);
    }} else on = R() > 0.52;
    if (on) d += 'M' + x + ' ' + y + 'h1v1h-1z';
  }}
  return `<svg width="120" height="120" viewBox="-1 -1 27 27" shape-rendering="crispEdges"><path d="${{d}}" fill="#1B2430"/></svg>`;
}};

function renderSidebar() {{
  const a = alunos.find(x => x.token === selectedRa) || alunos[0];
  if (!a) return;
  selectedRa = a.token;
  $('#top-nome').textContent = a.nome;
  $('#sb-nome').textContent = a.nome;
  $('#sb-ra').textContent = a.token;
  $('#sb-curso').textContent = a.curso;
  $('#sb-nivel').textContent = (a.titulo || 'GRADUAÇÃO').toUpperCase();
  $('#sb-status').innerHTML = `<span class="pill-st ${{esc(a.status)}}">${{esc(a.status).toUpperCase()}}</span>`;
  $('#sb-email').textContent = a.email || '—';
  $('#sb-entrada').textContent = a.entrada || '2023.2';
  $('#sb-uid').textContent = a.uid_carteirinha || 'SEM UID';
  $('#sb-hce').textContent = a.codigo_hce || '—';
  $('#sb-photo').innerHTML = a.foto_url_absoluta
    ? `<img src="${{esc(a.foto_url_absoluta)}}" alt="Foto">`
    : 'Sem foto';
}}

function renderTabela() {{
  $('#count-alunos').textContent = alunos.length;
  $('#assoc-ra').innerHTML = alunos.map(a =>
    `<option value="${{esc(a.token)}}"${{a.token === selectedRa ? ' selected' : ''}}>${{esc(a.nome)}} — RA ${{esc(a.token)}} [${{esc(a.status).toUpperCase()}}] (${{esc(a.uid_carteirinha || 'SEM UID')}})</option>`
  ).join('');

  $('#alunos-tbody').innerHTML = alunos.map(a => {{
    const pode = (a.status || '').toLowerCase() === 'ativo' && Boolean(a.uid_carteirinha);
    return `<tr class="${{a.token === selectedRa ? 'selected' : ''}}" onclick="selecionarAluno('${{esc(a.token)}}')">
      <td><a href="javascript:void(0)"><strong>${{esc(a.nome)}}</strong></a><br><span style="color:#556">${{esc(a.curso)}}</span></td>
      <td><code>${{esc(a.token)}}</code></td>
      <td>${{a.uid_carteirinha ? `<code>${{esc(a.uid_carteirinha)}}</code>` : '<span style="color:#888">Sem UID</span>'}}</td>
      <td>${{a.codigo_hce ? `<code>${{esc(a.codigo_hce)}}</code>` : '—'}}</td>
      <td>
        <select class="s-in st-inline" data-ra="${{esc(a.token)}}" onclick="event.stopPropagation()" style="padding:3px 5px;font-size:10.5px">
          <option value="ativo"${{a.status === 'ativo' ? ' selected' : ''}}>ATIVO</option>
          <option value="inadimplente"${{a.status === 'inadimplente' ? ' selected' : ''}}>INADIMPLENTE</option>
          <option value="trancado"${{a.status === 'trancado' ? ' selected' : ''}}>TRANCADO</option>
        </select>
      </td>
      <td><span class="pill-st ${{pode ? 'ativo' : 'trancado'}}">${{pode ? 'SIM' : 'NÃO'}}</span></td>
      <td onclick="event.stopPropagation()">
        <div style="display:flex;gap:4px;flex-wrap:wrap">
          ${{a.uid_carteirinha ? `<button type="button" class="btn-sigaa light" style="padding:3px 6px" onclick="desvincularUid('${{esc(a.token)}}')">Desvincular</button>` : ''}}
          <button type="button" class="btn-sigaa warn" style="padding:3px 6px" onclick="excluirAluno('${{esc(a.token)}}')">Excluir</button>
        </div>
      </td>
    </tr>`;
  }}).join('');
}}

function selecionarAluno(ra) {{
  selectedRa = ra;
  $('#wallet-qr-box').classList.remove('open');
  renderSidebar();
  renderTabela();
}}

function preencherFormComSelecionado() {{
  const a = alunos.find(x => x.token === selectedRa) || alunos[0];
  if (!a) return;
  $('#new-ra').value = a.token || '';
  $('#new-nome').value = a.nome || '';
  $('#new-uid').value = a.uid_carteirinha || '';
  $('#new-hce').value = a.codigo_hce || '';
  $('#new-curso').value = a.curso || '';
  $('#new-turma').value = a.turma || '';
  $('#new-titulo').value = a.titulo || 'ESTUDANTE';
  $('#new-nivel').value = a.nivel || 'graduacao';
  $('#new-entrada').value = a.entrada || '2023.2';
  $('#new-status').value = a.status || 'ativo';
  alertSigaa('Dados de ' + a.nome + ' carregados para edição. Altere o que desejar e clique em Salvar.');
}}

async function carregarPainel() {{
  const r = await fetch('/api/admin/painel');
  const d = await r.json();
  alunos = d.alunos || [];
  invalidos = d.cartoes_invalidos || [];
  $('#invalid-chips').innerHTML = invalidos.length
    ? invalidos.map(c => `<button type="button" class="chip-uid" onclick="usarUid('${{esc(c.uid)}}')">${{esc(c.uid)}} (${{esc(c.origem)}} · ${{c.tentativas}}x)</button>`).join('')
    : '<span style="color:#556">Nenhuma leitura não associada pendente.</span>';
  renderSidebar();
  renderTabela();
}}

function usarUid(uid) {{
  $('#assoc-uid').value = uid;
  $('#new-uid').value = uid;
  alertSigaa('UID ' + uid + ' preenchido! Escolha o aluno pelo RA e clique em Associar UID.');
}}

async function registrarLeituraScanner(uid, origem = 'Scanner NFC Celular') {{
  const r = await fetch('/api/admin/scanner', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ uid, origem }})
  }});
  const d = await r.json();
  if (d.ja_associado && d.aluno) {{
    selectedRa = d.aluno.token;
    alertSigaa(`Cartão ${{uid}} já está associado a ${{d.aluno.nome}} (RA ${{d.aluno.token}}).`);
  }} else {{
    usarUid(uid);
  }}
  await carregarPainel();
}}

async function simularLeituraScanner() {{
  const uid = $('#manual-scan-uid').value.trim().toUpperCase();
  if (!uid) {{ alert('Digite um UID para registrar.'); return; }}
  $('#manual-scan-uid').value = '';
  await registrarLeituraScanner(uid, 'Scanner Manual');
}}

$('#btn-scan-nfc').onclick = async () => {{
  if ('NDEFReader' in window) {{
    try {{
      const reader = new NDEFReader();
      await reader.scan();
      alertSigaa('Scanner NFC ativo! Aproxime o cartão físico da traseira do celular...');
      reader.onreading = ev => {{
        const uid = (ev.serialNumber || '').replace(/:/g, '').toUpperCase();
        if (uid) registrarLeituraScanner(uid, 'Scanner NFC Celular');
      }};
    }} catch (e) {{
      alert('Erro ao abrir NFC: ' + (e.message || 'verifique permissões do navegador'));
    }}
  }} else {{
    alert('Web NFC disponível no Chrome para Android. No computador, digite o UID no campo ao lado ou aproxime o cartão no App Android.');
  }}
}};

$('#btn-assoc').onclick = async () => {{
  const ra = $('#assoc-ra').value;
  const uid_fisico = $('#assoc-uid').value.trim();
  const codigo_hce = $('#assoc-hce').value.trim();
  const status = $('#assoc-status').value;
  if (!uid_fisico) {{ alert('Informe o UID físico.'); return; }}
  const r = await fetch('/api/admin/associar-uid', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ ra, uid_fisico, codigo_hce: codigo_hce || null, status: status || null }})
  }});
  const d = await r.json();
  if (!r.ok) {{ alert(d.detail || 'Erro ao associar'); return; }}
  $('#assoc-uid').value = '';
  $('#assoc-hce').value = '';
  selectedRa = ra;
  alertSigaa(`UID ${{d.aluno.uid_carteirinha}} associado ao RA ${{ra}} (${{d.aluno.nome}})!`);
  await carregarPainel();
}};

$('#form-add').onsubmit = async e => {{
  e.preventDefault();
  const fd = new FormData(e.target);
  const r = await fetch('/admin/adicionar', {{
    method: 'POST',
    headers: {{ 'Accept': 'application/json' }},
    body: fd
  }});
  const d = await r.json();
  if (!r.ok) {{ alert(d.detail || 'Erro ao salvar'); return; }}
  selectedRa = d.aluno.token;
  alertSigaa(`Registro de ${{d.aluno.nome}} salvo no banco legado!`);
  await carregarPainel();
}};

$('#alunos-tbody').onchange = async e => {{
  const sel = e.target.closest('.st-inline');
  if (!sel) return;
  await fetch(`/interno/aluno/${{encodeURIComponent(sel.dataset.ra)}}/status`, {{
    method: 'PATCH',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ status: sel.value }})
  }});
  alertSigaa(`Status do RA ${{sel.dataset.ra}} atualizado para ${{sel.value.toUpperCase()}}.`);
  await carregarPainel();
}};

async function desvincularUid(ra) {{
  await fetch('/api/admin/desvincular-uid', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ ra }})
  }});
  alertSigaa(`UID desvinculado do RA ${{ra}}.`);
  await carregarPainel();
}}

async function excluirAluno(ra) {{
  if (!confirm(`Remover o discente RA ${{ra}} do banco legado?`)) return;
  await fetch(`/api/admin/aluno/${{encodeURIComponent(ra)}}`, {{ method: 'DELETE' }});
  alertSigaa(`Discente RA ${{ra}} removido.`);
  await carregarPainel();
}}

$('#btn-emitir-wallet').onclick = async () => {{
  const a = alunos.find(x => x.token === selectedRa);
  if (!a || !a.uid_carteirinha) {{
    alert('Associe um UID físico ao discente antes de emitir para a Wallet.');
    return;
  }}
  const baseWallet = ($('#wallet-base-url').value || '{html.escape(WALLET_PUBLIC_URL)}').trim().replace(/[/]+$/, '');
  try {{ localStorage.setItem('sigaa-wallet-url', baseWallet); }} catch (_) {{}}
  const tokenCatraca = a.codigo_hce || a.uid_carteirinha;
  try {{
    await fetch(`${{BROKER_URL}}/wallet/provisionar`, {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ token: tokenCatraca, origem: 'sigaa_admin' }})
    }});
    carregarLogsBroker();
  }} catch (_) {{}}
  const urlWallet = `${{baseWallet}}/wally.html?uid=${{encodeURIComponent(a.uid_carteirinha)}}`;
  $('#wallet-qr').innerHTML = qrSvg(urlWallet);
  $('#wallet-direct-link').href = urlWallet;
  $('#wallet-qr-box').classList.add('open');
  $('#link-wallet-top').href = urlWallet;
  $('#side-wallet-link').href = urlWallet;
}};

async function carregarLogsBroker() {{
  const tb = $('#logs-tbody');
  try {{
    const r = await fetch(`${{BROKER_URL}}/logs`);
    const d = await r.json();
    const logs = (d.logs || []).slice(0, 12);
    tb.innerHTML = logs.length
      ? logs.map(l => `<tr><td>${{esc((l.timestamp || '').replace('T', ' '))}}</td><td>${{esc(l.recurso)}}</td><td><code>${{esc(l.token)}}</code></td><td><span class="pill-st ${{l.autorizado ? 'ativo' : 'trancado'}}">${{l.autorizado ? 'Liberado' : 'Negado'}}</span></td><td>${{esc(l.motivo)}}</td></tr>`).join('')
      : '<tr><td colspan="5" style="text-align:center;color:#556">Nenhum evento registrado no Broker ainda.</td></tr>';
  }} catch (_) {{
    tb.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#8A2F12">Broker offline ou acordando...</td></tr>';
  }}
}}

try {{
  const savedWalletUrl = localStorage.getItem('sigaa-wallet-url');
  if (savedWalletUrl) {{
    $('#wallet-base-url').value = savedWalletUrl;
    $('#link-wallet-top').href = savedWalletUrl.replace(/[/]+$/, '') + '/wally.html';
    $('#side-wallet-link').href = savedWalletUrl.replace(/[/]+$/, '') + '/wally.html';
  }}
}} catch (_) {{}}
carregarPainel();
carregarLogsBroker();
setInterval(carregarPainel, 5000);
setInterval(carregarLogsBroker, 4000);
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def sigaa_home():
    return render_sigaa_html()


@app.get("/admin", response_class=HTMLResponse)
def painel_admin_html():
    return render_sigaa_html()


@app.get("/health")
def health():
    return {"servico": "sistema-legado-sigaa", "status": "online", "banco": "sqlite"}
