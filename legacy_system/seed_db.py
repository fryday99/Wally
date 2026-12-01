"""
Cria o banco de dados SQLite da "instituição" (instituicao.db) a partir da planilha
banco_dados_carteirinha.xlsx (aba 'Discentes'), mantendo o RA (`token`) como chave
institucional no legado e associando `uid_carteirinha` + `codigo_hce` para uso na
catraca e na carteirinha digital.

Rode uma vez (ou sempre que quiser resetar o banco):
    python3 seed_db.py
"""

import os
import re
import sqlite3
from datetime import datetime
import openpyxl

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "instituicao.db")
XLSX_CANDIDATES = [
    os.path.join(BASE_DIR, "banco_dados_carteirinha.xlsx"),
    os.path.join(BASE_DIR, "..", "banco_dados_carteirinha.xlsx"),
]

FALLBACK_ALUNOS = [
    ("11202320826", "ALISON VIANA DIAS", "CIÊNCIA E TECNOLOGIA/PROGRAD", "TDB2ESMA002-23SA", "ATIVO", "EE7FC0F7"),
    ("11202421752", "CAIO CAMARGO VENANCIO", "CIÊNCIA E TECNOLOGIA/PROGRAD", "TDB2ESMA002-23SA", "ATIVO", "UID-0002"),
    ("11202421578", "CLARA DIAS FERRO", "CIÊNCIA E TECNOLOGIA/PROGRAD", "TDB2ESMA002-23SA", "ATIVO", "UID-0003"),
    ("11202320258", "GABRIEL GOMES SANTOS", "CIÊNCIA E TECNOLOGIA/PROGRAD", "TDB2ESMA002-23SA", "ATIVO", "UID-0004"),
    ("11202532639", "HAYDAR HUSSEIN MOHSEN", "CIÊNCIA E TECNOLOGIA/PROGRAD", "TDB2ESMA002-23SA", "ATIVO", "536BCD0D"),
    ("11202021735", "MURILO POCARLI DE CARVALHO", "CIÊNCIA E TECNOLOGIA/PROGRAD", "TDB2ESMA002-23SA", "ATIVO", "UID-0006"),
]


def gerar_codigo_hce(uid: str) -> str:
    limpo = re.sub(r"[^A-Z0-9]", "_", (uid or "").strip().upper())
    return f"TOKEN_{limpo}" if limpo else ""


def inferir_entrada(ra: str) -> str:
    # Ex: 11202320826 -> ano 2023 quadrimestre 2 -> 2023.2
    if len(ra) >= 7 and ra[2:6].isdigit():
        return f"{ra[2:6]}.{ra[6] if ra[6] in '123' else '2'}"
    return "2024.2"


def carregar_da_planilha():
    xlsx_path = next((p for p in XLSX_CANDIDATES if os.path.exists(p)), None)
    if not xlsx_path:
        print("Planilha não encontrada; usando dados internos dos 6 integrantes.")
        return FALLBACK_ALUNOS

    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    ws = wb["Discentes"] if "Discentes" in wb.sheetnames else wb.active

    registros = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0 or not row or not row[0]:
            continue
        ra = str(row[0]).strip()
        nome = str(row[1]).strip()
        curso = str(row[2]).strip()
        turma = str(row[3]).strip() if row[3] else "TDB2ESMA002-23SA"
        status = str(row[4]).strip().upper()
        uid = str(row[5]).strip().upper() if row[5] else f"UID-{i:04d}"
        registros.append((ra, nome, curso, turma, status, uid))

    print(f"Lidos {len(registros)} registros reais de: {xlsx_path}")
    return registros


def criar_banco():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE alunos (
            token TEXT PRIMARY KEY,
            uid_carteirinha TEXT UNIQUE,
            codigo_hce TEXT UNIQUE,
            nome TEXT NOT NULL,
            cpf TEXT NOT NULL,
            email TEXT NOT NULL,
            turma TEXT NOT NULL,
            curso TEXT NOT NULL,
            status TEXT NOT NULL,
            recursos_autorizados TEXT NOT NULL,
            titulo TEXT NOT NULL DEFAULT 'ESTUDANTE',
            nivel TEXT NOT NULL DEFAULT 'graduacao',
            validade TEXT NOT NULL DEFAULT '2027-03-31',
            foto_url TEXT NOT NULL DEFAULT '',
            entrada TEXT NOT NULL DEFAULT '2023.2'
        )
    """)

    cur.execute("""
        CREATE TABLE cartoes_invalidos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT UNIQUE NOT NULL,
            origem TEXT NOT NULL DEFAULT 'App Android',
            tentativas INTEGER NOT NULL DEFAULT 1,
            ultimo_registro TEXT NOT NULL
        )
    """)

    registros = carregar_da_planilha()
    alunos_db = []

    for idx, (ra, nome, curso, turma, status, uid) in enumerate(registros, start=1):
        primeiro_nome = nome.split()[0].lower()
        ultimo_nome = nome.split()[-1].lower()
        cpf_ficticio = f"{100 + idx:03d}.{200 + idx:03d}.{300 + idx:03d}-{10 + idx:02d}"
        email_ficticio = f"{primeiro_nome}.{ultimo_nome}@aluno.ufabc.edu.br"
        recursos = "catraca_principal,biblioteca,refeitorio" if status == "ATIVO" else ""

        alunos_db.append((
            ra,
            uid,
            gerar_codigo_hce(uid),
            nome,
            cpf_ficticio,
            email_ficticio,
            turma,
            curso,
            status.lower(),
            recursos,
            "ESTUDANTE",
            "graduacao",
            "2027-03-31",
            "",
            inferir_entrada(ra),
        ))

    alunos_db.append((
        "11202488888",
        None,
        None,
        "JULIANA FERREIRA LIMA",
        "109.209.309-19",
        "juliana.lima@aluno.ufabc.edu.br",
        "TDB2ESMA002-23SA",
        "Engenharia de Gestão",
        "ativo",
        "catraca_principal,biblioteca,refeitorio",
        "ESTUDANTE",
        "graduacao",
        "2027-03-31",
        "",
        "2024.2",
    ))

    cur.executemany(
        "INSERT INTO alunos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        alunos_db,
    )

    cur.execute(
        "INSERT INTO cartoes_invalidos (uid, origem, tentativas, ultimo_registro) VALUES (?, ?, ?, ?)",
        ("9B8929F0", "App Android", 1, datetime.now().isoformat(timespec="seconds")),
    )

    conn.commit()
    conn.close()
    print(f"Banco SQLite criado em {DB_PATH} com {len(alunos_db)} alunos.")


if __name__ == "__main__":
    criar_banco()
