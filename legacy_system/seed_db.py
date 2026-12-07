"""
Cria o banco de dados SQLite do sistema institucional (`instituicao.db`), com usuários
fictícios aleatórios, RAs aleatórios, dados sensíveis simulados (CPF, nascimento,
endereço, telefone), um administrador genérico principal e UIDs/HCEs para catraca.

Rode manualmente se quiser resetar o banco:
    python3 seed_db.py
"""

import os
import random
import re
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "instituicao.db")

NOMES_ALEATORIOS = [
    "LUCAS HENRIQUE ALMEIDA",
    "BEATRIZ OLIVEIRA COSTA",
    "RAFAEL MENDES FERREIRA",
    "MARIANA SANTOS RIBEIRO",
    "GUILHERME SOUZA MARTINS",
    "CAMILA RODRIGUES PEREIRA",
    "THIAGO BARBOSA NOGUEIRA",
    "LARISSA CARVALHO DIAS",
]

CURSOS_SIM = [
    "CIÊNCIA E TECNOLOGIA/PROGRAD",
    "ENGENHARIA DE CONTROLE E AUTOMAÇÃO",
    "CIÊNCIA DA COMPUTAÇÃO",
    "ENGENHARIA DE GESTÃO",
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


def gerar_ra_aleatorio(usados: set[str]) -> str:
    while True:
        ano = random.choice(["2023", "2024", "2025", "2026"])
        ra = f"11{ano}{random.randint(10000, 99999)}"
        if ra not in usados:
            usados.add(ra)
            return ra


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
            entrada TEXT NOT NULL DEFAULT '2024.2',
            cargo TEXT NOT NULL DEFAULT 'Estudante',
            data_nascimento TEXT NOT NULL DEFAULT '2003-04-15',
            endereco TEXT NOT NULL DEFAULT 'Av. dos Estados, 5001 - Santo André/SP',
            telefone TEXT NOT NULL DEFAULT '(11) 99999-0000',
            senha TEXT NOT NULL DEFAULT 'ufabc123'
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

    cur.execute("""
        CREATE TABLE acessos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo_lido TEXT NOT NULL,
            nome TEXT NOT NULL,
            autorizado INTEGER NOT NULL,
            data_hora TEXT NOT NULL
        )
    """)

    alunos_db = [
        (
            "ADMIN-001", "UID-ADMIN-01", "TOKEN_ADMIN_01",
            "ADMINISTRADOR DO SISTEMA", "000.111.222-99",
            "admin@ufabc.edu.br", "NTI-ADMIN",
            "Administração Acadêmica", "ativo",
            "catraca_principal,biblioteca,refeitorio",
            "ADMINISTRADOR", "admin", "2029-12-31", "", "2020.1", "Administrador",
            "1985-06-10", "Bloco A - Sala 102, Campus Santo André/SP", "(11) 4996-0001", "admin123",
        )
    ]

    ras_usados = {"ADMIN-001"}
    nomes_sorteados = random.sample(NOMES_ALEATORIOS, 6)
    uids_iniciais = ["536BCD0D", "EE7FC0F7", "UID-0003", "UID-0004", "UID-0005", None]

    for idx, nome in enumerate(nomes_sorteados, start=1):
        ra = gerar_ra_aleatorio(ras_usados)
        uid = uids_iniciais[idx - 1]
        primeiro_nome = nome.split()[0].lower()
        ultimo_nome = nome.split()[-1].lower()
        cpf_ficticio = f"{random.randint(100, 999)}.{random.randint(100, 999)}.{random.randint(100, 999)}-{random.randint(10, 99)}"
        email_ficticio = f"{primeiro_nome}.{ultimo_nome}@aluno.ufabc.edu.br"
        nasc_ficticio = f"200{random.randint(1, 5)}-{random.randint(1, 12):02d}-{random.randint(10, 28):02d}"
        end_ficticio = ENDERECOS_SIM[(idx - 1) % len(ENDERECOS_SIM)]
        tel_ficticio = f"(11) 9{random.randint(1000, 9999)}-{random.randint(1000, 9999)}"
        curso = CURSOS_SIM[(idx - 1) % len(CURSOS_SIM)]
        entrada = f"{ra[2:6]}.2"

        alunos_db.append((
            ra, uid, gerar_codigo_hce(uid) if uid else None,
            nome, cpf_ficticio, email_ficticio,
            "TDB2ESMA002-23SA", curso, "ativo",
            "catraca_principal,biblioteca,refeitorio",
            "ESTUDANTE", "graduacao", "2027-03-31", "",
            entrada, "Estudante", nasc_ficticio, end_ficticio, tel_ficticio, "ufabc123",
        ))

    cur.executemany(
        "INSERT INTO alunos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        alunos_db,
    )

    cur.execute(
        "INSERT INTO cartoes_invalidos (uid, origem, tentativas, ultimo_registro) VALUES (?, ?, ?, ?)",
        ("9B8929F0", "App Android", 1, datetime.now().isoformat(timespec="seconds")),
    )

    conn.commit()
    conn.close()
    print(f"Banco SQLite criado em {DB_PATH} com {len(alunos_db)} usuários aleatórios.")


if __name__ == "__main__":
    criar_banco()
