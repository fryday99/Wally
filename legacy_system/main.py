"""
SISTEMA LEGADO (UniGestão Backend) — representa o sistema de TI da instituição.
Serviço no Render: https://legacy-system-cyc5.onrender.com

Expõe:
  1. GET /validar?id=X&recurso=Y  -> ÚNICA rota chamada pelo Broker.
                                     Valida SOMENTE por `uid_carteirinha` ou `codigo_hce`
                                     (recusa RA diretamente para proteger o aluno).
                                     Devolve só { autorizado, status_geral }.

  2. POST /vincular               -> Compatível com o App Android (`carterinha_123_(1).apk`)
                                     e com o Wally Web. Valida `uid_fisico` no banco legado
                                     e devolve metadados da carteirinha + `codigo_hce`.

  3. /admin e /api/admin/*        -> Espelho do painel `eusohaydar.pythonanywhere.com/admin`,
                                     incluindo Cartões Inválidos Recentes, upload de foto
                                     e associação de UID ao aluno existente no legado por RA.

  4. Rotas /interno/*             -> Usadas pelo UniGestão e comparação LGPD.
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


def garantir_diretorios_e_logo():
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    logo_path = os.path.join(UPLOADS_DIR, "wally_logo.png")
    if not os.path.exists(logo_path):
        with open(logo_path, "wb") as f:
            f.write(base64.b64decode(WALLY_LOGO_B64))


def migrar_banco_se_necessario(conn: sqlite3.Connection):
    """Garante compatibilidade caso o instituicao.db já exista do commit anterior."""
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

    # Preenche codigo_hce automático para alunos que já tinham uid_carteirinha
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


app = FastAPI(title="Sistema Legado da Instituição (UniGestão / Wally)", lifespan=lifespan)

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
    d["cor_fundo"] = cor_fundo
    d["cor_texto"] = cor_texto
    d["foto_url_absoluta"] = foto
    d["logo_url_absoluta"] = logo
    return d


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
    status: str  # "ativo" | "inadimplente" | "trancado"


class VincularRequest(BaseModel):
    uid_fisico: Optional[str] = None
    uid: Optional[str] = None


class AssociarUidRequest(BaseModel):
    ra: str
    uid_fisico: str
    codigo_hce: Optional[str] = None
    status: Optional[str] = None


class DesvincularUidRequest(BaseModel):
    ra: str


# --- 1. Rota mínima para o Broker (somente UID / código HCE, nunca RA) ---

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
            # Se enviaram o RA diretamente na catraca, nega explicitamente
            if conn.execute("SELECT 1 FROM alunos WHERE UPPER(token) = ?", (token,)).fetchone():
                return {"autorizado": False, "status_geral": "ra_nao_aceito_use_uid"}

            registrar_cartao_invalido(conn, token, "Catraca / Broker")
            return {"autorizado": False, "status_geral": "credencial_nao_encontrada"}

        recursos = row["recursos_autorizados"].split(",") if row["recursos_autorizados"] else []
        autorizado = (row["status"].lower() == "ativo") and (recurso in recursos)
        return {"autorizado": autorizado, "status_geral": row["status"]}
    finally:
        conn.close()


# --- 2. Rota para o App Android (`carterinha_123_(1).apk`) e Wally Web ---

@app.post("/vincular")
def vincular_carteirinha(payload: VincularRequest, request: Request):
    uid = normalizar_uid(payload.uid_fisico or payload.uid)
    if not uid:
        return {"autorizado": False, "erro": "Informe o UID físico do cartão."}

    conn = get_conn()
    try:
        aluno = buscar_por_uid_ou_hce(conn, uid)
        if aluno is None:
            registrar_cartao_invalido(conn, uid, "App Android")
            return {
                "autorizado": False,
                "erro": f"UID {uid} não associado a nenhum aluno no sistema legado.",
            }

        status = (aluno["status"] or "").lower()
        if status != "ativo":
            return {
                "autorizado": False,
                "erro": f"Carteirinha bloqueada no legado (status: {status}).",
                "status": status,
                "nome": aluno["nome"],
                "matricula": aluno["token"],
            }

        codigo_hce = aluno["codigo_hce"]
        if not codigo_hce:
            codigo_hce = gerar_codigo_hce(aluno["uid_carteirinha"] or uid)
            conn.execute(
                "UPDATE alunos SET codigo_hce = ? WHERE token = ?",
                (codigo_hce, aluno["token"]),
            )
            conn.commit()
            aluno = buscar_por_uid_ou_hce(conn, uid)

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
            "instituicao": "UFABC · UniGestão",
            "titulo": dados["titulo"],
            "validade": dados["validade"],
            "status": dados["status"],
            "recursos_autorizados": dados["recursos_autorizados"],
            "cor_fundo": dados["cor_fundo"],
            "cor_texto": dados["cor_texto"],
            "foto_url": dados["foto_url_absoluta"],
            "logo_url": dados["logo_url_absoluta"],
        }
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


# --- 4. Rotas Admin (espelho de eusohaydar.pythonanywhere.com/admin + associação UID <-> RA) ---

@app.get("/api/admin/painel")
def api_admin_painel(request: Request):
    conn = get_conn()
    try:
        alunos = conn.execute("SELECT * FROM alunos ORDER BY rowid ASC").fetchall()
        invalidos = conn.execute(
            "SELECT * FROM cartoes_invalidos ORDER BY ultimo_registro DESC LIMIT 20"
        ).fetchall()
        return {
            "alunos": [serializar_aluno(a, request) for a in alunos],
            "cartoes_invalidos": [dict(c) for c in invalidos],
        }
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


@app.post("/admin/adicionar")
async def admin_adicionar(
    request: Request,
    uid: str = Form(...),
    nome: str = Form(...),
    titulo: str = Form("ESTUDANTE"),
    curso: str = Form("CIÊNCIA E TECNOLOGIA/PROGRAD"),
    matricula: str = Form(""),
    codigo_hce: str = Form(""),
    nivel: str = Form(""),
    status: str = Form("ativo"),
    foto: Optional[UploadFile] = File(None),
):
    uid_norm = normalizar_uid(uid)
    nome_norm = nome.strip().upper()
    ra = matricula.strip() or f"EXT-{uid_norm}"
    hce_norm = normalizar_uid(codigo_hce) if codigo_hce.strip() else gerar_codigo_hce(uid_norm)
    nivel_final = inferir_nivel(titulo, nivel)
    status_final = status.strip().lower() if status.strip().lower() in {"ativo", "inadimplente", "trancado"} else "ativo"
    foto_salva = await salvar_foto_upload(foto, ra)

    conn = get_conn()
    try:
        existente_ra = conn.execute("SELECT * FROM alunos WHERE token = ?", (ra,)).fetchone()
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
                SET uid_carteirinha = ?, codigo_hce = ?, nome = ?, curso = ?,
                    status = ?, recursos_autorizados = ?, titulo = ?, nivel = ?, foto_url = ?
                WHERE token = ?
                """,
                (
                    uid_norm, hce_norm, nome_norm, curso.strip() or existente_ra["curso"],
                    status_final, recursos, titulo.strip().upper() or existente_ra["titulo"],
                    nivel_final, foto_final, ra,
                ),
            )
        else:
            primeiro = nome_norm.split()[0].lower() if nome_norm else "aluno"
            conn.execute(
                """
                INSERT INTO alunos (
                    token, uid_carteirinha, codigo_hce, nome, cpf, email, turma,
                    curso, status, recursos_autorizados, titulo, nivel, validade, foto_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ra, uid_norm, hce_norm, nome_norm, "000.000.000-00",
                    f"{primeiro}.{ra.lower()}@aluno.ufabc.edu.br", "TDB2ESMA002-23SA",
                    curso.strip() or "CIÊNCIA E TECNOLOGIA/PROGRAD",
                    status_final, recursos, titulo.strip().upper() or "ESTUDANTE",
                    nivel_final, "2027-03-31", foto_salva,
                ),
            )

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


@app.get("/admin", response_class=HTMLResponse)
def painel_admin_html():
    """Painel HTML no estilo de `eusohaydar.pythonanywhere.com/admin` direto no sistema legado."""
    conn = get_conn()
    try:
        alunos = conn.execute("SELECT * FROM alunos ORDER BY rowid ASC").fetchall()
        vinculados = [a for a in alunos if a["uid_carteirinha"]]
        invalidos = conn.execute(
            "SELECT * FROM cartoes_invalidos ORDER BY ultimo_registro DESC LIMIT 15"
        ).fetchall()

        chips = "".join(
            f"<button type='button' class='chip' onclick=\"document.getElementById('uid').value='{html.escape(c['uid'])}';document.getElementById('uid_assoc').value='{html.escape(c['uid'])}'\">"
            f"{html.escape(c['uid'])} ({html.escape(c['origem'])})</button>"
            for c in invalidos
        ) or "<span class='muted'>Nenhum cartão inválido registrado ainda.</span>"

        opcoes_alunos = "".join(
            f"<option value='{html.escape(a['token'])}'>{html.escape(a['nome'])} — RA {html.escape(a['token'])} "
            f"[{html.escape(a['status']).upper()}] ({html.escape(a['uid_carteirinha'] or 'sem UID')})</option>"
            for a in alunos
        )

        linhas = "".join(
            f"""
            <tr>
              <td><code>{html.escape(a['uid_carteirinha'] or '')}</code></td>
              <td>{html.escape(a['nome'])}</td>
              <td>{html.escape(a['token'])}</td>
              <td><code>{html.escape(a['codigo_hce'] or '')}</code></td>
              <td><span class='badge {html.escape(a['status'])}'>{html.escape(a['status']).upper()}</span></td>
              <td>
                <form action='/admin/remover/{html.escape(a['uid_carteirinha'])}' method='POST' style='display:inline'>
                  <button type='submit' class='btn-del'>Remover UID</button>
                </form>
              </td>
            </tr>
            """
            for a in vinculados
        )

        return HTMLResponse(f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Painel de Cadastro - Wally (Legado)</title>
<style>
  body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:#0f172a; color:#e2e8f0; padding:24px; }}
  .wrap {{ max-width:960px; margin:0 auto; display:grid; gap:20px; }}
  .card {{ background:#1e293b; border:1px solid #334155; border-radius:14px; padding:20px; }}
  h1, h2 {{ margin:0 0 12px; }}
  .muted {{ color:#94a3b8; font-size:13px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px; }}
  label {{ display:flex; flex-direction:column; gap:6px; font-size:13px; color:#cbd5e1; }}
  input, select {{ padding:10px; border-radius:8px; border:1px solid #334155; background:#0f172a; color:#e2e8f0; }}
  button {{ background:#38bdf8; color:#0f172a; border:0; border-radius:8px; padding:10px 16px; font-weight:700; cursor:pointer; }}
  .btn-del {{ background:#ef4444; color:#fff; padding:6px 12px; font-size:12px; }}
  .chip {{ background:#334155; color:#f8fafc; border:1px solid #475569; margin:4px 6px 0 0; padding:6px 12px; font-size:13px; }}
  table {{ width:100%; border-collapse:collapse; font-size:14px; }}
  th, td {{ text-align:left; padding:10px; border-bottom:1px solid #334155; }}
  th {{ color:#94a3b8; font-size:12px; text-transform:uppercase; }}
  .badge {{ padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; }}
  .badge.ativo {{ background:rgba(34,197,94,.2); color:#4ade80; }}
  .badge.inadimplente {{ background:rgba(245,158,11,.2); color:#fbbf24; }}
  .badge.trancado {{ background:rgba(239,68,68,.2); color:#f87171; }}
</style>
</head>
<body>
<div class="wrap">
  <div>
    <h1>Painel de Usuários — Wally (Sistema Legado)</h1>
    <div class="muted">Banco: <code>instituicao.db</code> · Endpoint App Android: <code>POST /vincular</code></div>
  </div>

  <div class="card">
    <h2>Cartões Inválidos Recentes (clique para preencher o UID)</h2>
    <div>{chips}</div>
  </div>

  <div class="card">
    <h2>Associar UID a Aluno Existente no Legado (por RA)</h2>
    <p class="muted">A catraca consulta o UID/Token HCE em vez do RA para proteger os dados do aluno.</p>
    <div class="grid">
      <label>Aluno no Sistema Legado (RA)<select id="ra_assoc">{opcoes_alunos}</select></label>
      <label>UID do Cartão Físico *<input id="uid_assoc" placeholder="Ex: 536BCD0D"></label>
      <label>Código HCE (opcional)<input id="hce_assoc" placeholder="Gerado automaticamente"></label>
    </div>
    <div style="margin-top:12px">
      <button type="button" onclick="associar()">Associar UID ao Aluno</button>
    </div>
  </div>

  <div class="card">
    <h2>Adicionar Novo Usuário</h2>
    <form action="/admin/adicionar" method="POST" enctype="multipart/form-data">
      <div class="grid">
        <label>UID do Cartão Físico *<input id="uid" name="uid" required placeholder="Ex: 536BCD0D"></label>
        <label>Nome Completo *<input name="nome" required placeholder="Ex: Maria Silva"></label>
        <label>Título (ESTUDANTE, FUNCIONÁRIO)<input name="titulo" value="ESTUDANTE"></label>
        <label>Curso / Cargo<input name="curso" placeholder="Ex: Engenharia de Controle e Automação"></label>
        <label>Matrícula / RA<input name="matricula" placeholder="Ex: 11202500000"></label>
        <label>Código HCE (opcional)<input name="codigo_hce" placeholder="Ex: TOKEN_MARIA_001"></label>
        <label>Status<select name="status"><option value="ativo">ATIVO</option><option value="inadimplente">INADIMPLENTE</option><option value="trancado">TRANCADO</option></select></label>
        <label>Foto do Usuário<input type="file" name="foto" accept=".jpg,.jpeg,.png,.webp"></label>
      </div>
      <div style="margin-top:12px"><button type="submit">Salvar Usuário</button></div>
    </form>
  </div>

  <div class="card">
    <h2>Usuários Cadastrados com UID ({len(vinculados)})</h2>
    <table>
      <thead><tr><th>UID</th><th>Nome</th><th>Matrícula (RA)</th><th>Código HCE</th><th>Status</th><th>Ação</th></tr></thead>
      <tbody>{linhas}</tbody>
    </table>
  </div>
</div>
<script>
async function associar() {{
  const ra = document.getElementById('ra_assoc').value;
  const uid_fisico = document.getElementById('uid_assoc').value.trim();
  const codigo_hce = document.getElementById('hce_assoc').value.trim();
  if (!uid_fisico) {{ alert('Informe o UID físico.'); return; }}
  const resp = await fetch('/api/admin/associar-uid', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ ra, uid_fisico, codigo_hce: codigo_hce || null }})
  }});
  const data = await resp.json();
  if (!resp.ok) {{ alert(data.detail || 'Erro ao associar UID'); return; }}
  location.reload();
}}
</script>
</body>
</html>""")
    finally:
        conn.close()


@app.get("/")
def health():
    return {"servico": "sistema-legado-unigestao", "status": "online", "banco": "sqlite"}
