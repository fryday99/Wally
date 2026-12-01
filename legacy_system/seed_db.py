"""
Cria o banco de dados SQLite do sistema legado (`instituicao.db`), com usuários
cadastrados, dados sensíveis fictícios (CPF, nascimento, endereço, telefone),
cargos simulados (incluindo Usuário Master) e associação de UID/HCE.

Rode manualmente se quiser resetar o banco:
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

ENDERECOS_SIM = [
    "Av. dos Estados, 5001 - Bangú, Santo André/SP",
    "Rua Santa Adélia, 166 - Santo André/SP",
    "Rua das Figueiras, 410 - Jardim, Santo André/SP",
    "Av. Industrial, 890 - Campestre, Santo André/SP",
    "Av. Atlântica, 320 - Valparaíso, Santo André/SP",
    "Rua XV de Novembro, 200 - Centro, São Bernardo/SP",
]


def gerar_codigo_hce(uid: str) -> str:
    limpo = re.sub(r"[^A-Z0-9]", "_", (uid or "").strip().upper())
    return f"TOKEN_{limpo}" if limpo else ""


def inferir_entrada(ra: str) -> str:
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
            entrada TEXT NOT NULL DEFAULT '2023.2',
            cargo TEXT NOT NULL DEFAULT 'Estudante',
            data_nascimento TEXT NOT NULL DEFAULT '2003-04-15',
            endereco TEXT NOT NULL DEFAULT 'Av. dos Estados, 5001 - Santo André/SP',
            telefone TEXT NOT NULL DEFAULT '(11) 99999-0000'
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

    alunos_db = [
        (
            "MASTER-001", "UID-MASTER-01", "TOKEN_MASTER_01",
            "ADMINISTRADOR MASTER (NTI)", "000.111.222-99",
            "master.nti@ufabc.edu.br", "NTI-ADMIN",
            "Núcleo de Tecnologia da Informação", "ativo",
            "catraca_principal,biblioteca,refeitorio",
            "MASTER ADMIN", "master", "2029-12-31", "", "2020.1", "Usuário Master",
            "1985-06-10", "Bloco A - Sala 102, Campus Santo André/SP", "(11) 4996-0001",
        )
    ]

    registros = carregar_da_planilha()
    for idx, (ra, nome, curso, turma, status, uid) in enumerate(registros, start=1):
        primeiro_nome = nome.split()[0].lower()
        ultimo_nome = nome.split()[-1].lower()
        cpf_ficticio = f"{100 + idx:03d}.{200 + idx:03d}.{300 + idx:03d}-{10 + idx:02d}"
        email_ficticio = f"{primeiro_nome}.{ultimo_nome}@aluno.ufabc.edu.br"
        nasc_ficticio = f"200{idx % 5}-0{(idx % 9) + 1}-{10 + idx:02d}"
        end_ficticio = ENDERECOS_SIM[(idx - 1) % len(ENDERECOS_SIM)]
        tel_ficticio = f"(11) 98{idx:03d}-{1000 + idx * 111:04d}"
        recursos = "catraca_principal,biblioteca,refeitorio" if status == "ATIVO" else ""

        alunos_db.append((
            ra, uid, gerar_codigo_hce(uid), nome, cpf_ficticio, email_ficticio,
            turma, curso, status.lower(), recursos, "ESTUDANTE", "graduacao",
            "2027-03-31", "", inferir_entrada(ra), "Estudante",
            nasc_ficticio, end_ficticio, tel_ficticio,
        ))

    extras = [
        (
            "22301190044", "UID-POS-01", "TOKEN_POS_001",
            "RENATA ALVES SOUZA", "222.333.444-07",
            "renata.souza@ufabc.edu.br", "POS-COMP",
            "Mestrado em Ciência da Computação", "ativo",
            "catraca_principal,biblioteca,refeitorio",
            "PÓS-GRADUAÇÃO", "pos", "2027-03-31", "", "2025.1", "Pós-graduação",
            "1998-03-15", "Rua Catequese, 512 - Santo André/SP", "(11) 97711-2233",
        ),
        (
            "FUNC-00231", "UID-FUNC-01", "TOKEN_FUNC_001",
            "MARCOS PEREIRA LIMA", "333.444.555-08",
            "marcos.lima@ufabc.edu.br", "PROGRAD-SEC",
            "Pró-Reitoria de Graduação · Secretaria", "ativo",
            "catraca_principal,biblioteca,refeitorio",
            "FUNCIONÁRIO", "funcionario", "2028-12-31", "", "2021.2", "Técnico Administrativo",
            "1989-10-09", "Av. Pereira Barreto, 1400 - Santo André/SP", "(11) 96622-3344",
        ),
        (
            "DOC-00412", "UID-DOC-01", "TOKEN_DOC_001",
            "PROF. CARLOS EDUARDO MENDES", "444.555.666-09",
            "carlos.mendes@ufabc.edu.br", "CMCC",
            "Centro de Matemática, Computação e Cognição", "ativo",
            "catraca_principal,biblioteca,refeitorio",
            "DOCENTE", "funcionario", "2028-12-31", "", "2019.1", "Docente",
            "1978-11-22", "Rua Bela Vista, 880 - São Bernardo/SP", "(11) 95533-4455",
        ),
        (
            "11202488888", None, None,
            "JULIANA FERREIRA LIMA", "555.666.777-10",
            "juliana.lima@aluno.ufabc.edu.br", "TDB2ESMA002-23SA",
            "Engenharia de Gestão", "ativo",
            "catraca_principal,biblioteca,refeitorio",
            "ESTUDANTE", "graduacao", "2027-03-31", "", "2024.2", "Estudante",
            "2004-01-18", "Rua Oratório, 88 - Santo André/SP", "(11) 94455-6677",
        ),
    ]
    alunos_db.extend(extras)

    cur.executemany(
        "INSERT INTO alunos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        alunos_db,
    )

    cur.execute(
        "INSERT INTO cartoes_invalidos (uid, origem, tentativas, ultimo_registro) VALUES (?, ?, ?, ?)",
        ("9B8929F0", "App Android", 1, datetime.now().isoformat(timespec="seconds")),
    )

    conn.commit()
    conn.close()
    print(f"Banco SQLite criado em {DB_PATH} com {len(alunos_db)} usuários.")


if __name__ == "__main__":
    criar_banco()
