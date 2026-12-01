# Wally — Carteira Mobile (Usuário) + SIGAA Legado (Admin) + Broker LGPD

Estrutura pronta para os **3 serviços do Render** em `fryday99/Wally`:
1. **`legacy_system/`** → `https://legacy-system-cyc5.onrender.com` (UFABC - SIGAA Admin + Banco alterável + Scanner NFC + `/vincular` para APK)
2. **`broker/`** → `https://wally-5yxw.onrender.com` (Intermediador de acesso por UID/HCE sem dados pessoais)
3. **`frontend/`** → Static Site **Wally** (`wally.html` otimizado para celular como Wallet do usuário)

## O que foi atualizado

- **Wallet do Usuário (`frontend/wally.html` e `frontend/index.html`)**:
  - Visual limpo e **otimizado exclusivamente para celulares** (sem menus de Admin ou Demo).
  - Permite **ler cartão físico NFC**, **associar o UID ao RA** se ainda não estiver vinculado (`/api/wallet/associar-ra`), **emitir a carteirinha** (`/vincular`), passar na catraca via Broker (enviando UID/HCE, nunca o RA) e emular/gravar NFC (`AID F0010203040506`).
- **Sistema Legado com visual do SIGAA (`legacy_system/main.py` e `legacy_system/seed_db.py`)**:
  - Interface fiel ao **UFABC - SIGAA** (`GET /` e `GET /admin`), com **banco SQLite alterável** (cadastrar, editar, desvincular, excluir, upload de foto e alterar status).
  - **Scanner NFC pelo celular** integrado diretamente no SIGAA (`📡 Escanear Cartão NFC no Celular`) + fila em tempo real de **Cartões não vinculados recentes**.
  - Botão **Emitir / Copiar para Wallet** que gera QR Code e link direto para o celular abrir no `wally.html` (linkado ao Admin).
  - Compatível com o APK físico (`POST /vincular`) que aciona a catraca real.

## Como atualizar no Render

1. Copie os arquivos desta pasta `Wally/` para a sua cópia local de `https://github.com/fryday99/Wally`.
2. *(Recomendado)* Apague o arquivo antigo `legacy_system/instituicao.db` antes de subir (ou rode `python legacy_system/seed_db.py`) para já iniciar com a nova estrutura e os UIDs atualizados (se não apagar, o `legacy_system/main.py` migra automaticamente ao iniciar).
3. Faça `git push origin main` para atualizar os 3 serviços no Render.
4. No **App Android (`carterinha_123_(1).apk`)**, use como servidor:
   `https://legacy-system-cyc5.onrender.com`
