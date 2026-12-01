# Wally — Hub + Wallet Mobile (Usuário) + SIGAA Admin + Backlog + Broker LGPD

Estrutura pronta para os **3 serviços do Render** em `fryday99/Wally`:
1. **`legacy_system/`** → `https://legacy-system-cyc5.onrender.com` (UFABC - SIGAA Admin + `/backlog`)
2. **`broker/`** → `https://wally-5yxw.onrender.com` (Broker de Autorização LGPD)
3. **`frontend/`** → Static Site **Wally** (`https://wally-pvi3.onrender.com`)

## Separação das telas

- **Central de Links (`frontend/index.html`)**: Hub com atalho direto para todas as telas do projeto.
- **Wallet do Usuário (`frontend/wally.html`)**:
  - Otimizada para celulares, sem menus administrativos.
  - **Sem UID na interface**, sem painel de credencial e sem painel de acessos.
  - Apenas **lê a carteirinha via NFC** e associa ao registro já existente no banco institucional (`POST /vincular`).
- **Sistema Legado / Administrador (`legacy_system/main.py` — `/` e `/admin`)**:
  - Visual do **UFABC - SIGAA ADMIN**, com tabela de usuários cadastrados, **simulação de cargos** (`Usuário Master`, `Técnico / Secretaria`, `Docente`, `Discente`), **Usuário Master (`MASTER-001`)** e banco alterável.
- **Backlog (`frontend/backlog.html` e `legacy_system` `/backlog`)**:
  - **Cadastro e associação de UID via scanner NFC do celular** (e chips de leituras inválidas recentes).
  - **Credenciais emitidas** (`UID Físico` ↔ `Código HCE`).
  - **Histórico de acessos na catraca** (logs do Broker).

## Como atualizar no Render

1. Copie os arquivos de `C:\Users\aliso\.gemini\antigravity\scratch\Wally\` para o repositório `fryday99/Wally`.
2. *(Recomendado)* Remova `legacy_system/instituicao.db` antigo antes do commit (ou rode `python legacy_system/seed_db.py`) para iniciar já com `MASTER-001` e a coluna `cargo` preenchida.
3. Faça `git push origin main` para atualizar automaticamente os 3 serviços no Render.
