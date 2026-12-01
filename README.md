# Wally — Carteirinha Universitária + Legado (UID ↔ RA) + Broker LGPD

Estrutura pronta para os **3 serviços do Render** em `fryday99/Wally`:
1. **`legacy_system/`** → `https://legacy-system-cyc5.onrender.com`
2. **`broker/`** → `https://wally-5yxw.onrender.com`
3. **`frontend/`** → Static Site **Wally**

## O que foi incorporado

- **Sistema Legado (`legacy_system/main.py` e `seed_db.py`)**:
  - Banco SQLite (`instituicao.db`) com migração automática na inicialização (adiciona `codigo_hce`, `titulo`, `nivel`, `validade`, `foto_url` e tabela `cartoes_invalidos` caso o `.db` antigo já exista).
  - `GET /validar`: valida **somente por `uid_carteirinha` ou `codigo_hce`**. Se enviarem o RA diretamente, nega com `ra_nao_aceito_use_uid`.
  - `POST /vincular`: compatível com o App Android (`carterinha_123_(1).apk`) e `wally.html`.
  - `GET /admin`, `POST /admin/adicionar`, `POST /admin/remover/{uid}` e `/api/admin/*`: painel completo com **Cartões Inválidos Recentes**, upload de foto (`/fotos/...`) e **Associação de UID a aluno existente por RA**.
- **Broker (`broker/main.py`)**:
  - Aponta para `https://legacy-system-cyc5.onrender.com` (com `timeout=12` para suportar cold start do plano gratuito do Render).
  - Valida `/acesso` e `/wallet/provisionar` usando `uid_carteirinha` ou `codigo_hce`, sem nunca guardar RA ou dados pessoais.
- **Frontend (`frontend/`)**:
  - `wally.html`: vinculação por UID/NFC (`/vincular`), foto do aluno, token HCE (`AID F0010203040506`), botão **Sair**, status no legado e validação na catraca usando UID/HCE.
  - `admin.html`: painel administrativo integrado ao legado para associar UID ↔ RA, ver cartões inválidos recentes e cadastrar usuários com foto.
  - `unigestao.html` e `demo_broker.html`: atualizados para usar UID/HCE em vez de RA na catraca e testar o bloqueio de RA direto.

## Como atualizar no Render

1. Copie os arquivos desta pasta `Wally/` para a sua cópia local do repositório `https://github.com/fryday99/Wally` (substituindo `legacy_system/`, `broker/`, `frontend/` e `requirements.txt`).
2. *(Opcional)* Se quiser recriar o `legacy_system/instituicao.db` do zero com os UIDs `EE7FC0F7` e `536BCD0D`, apague o `legacy_system/instituicao.db` antigo ou rode `python legacy_system/seed_db.py` antes do commit (mesmo sem apagar, o `legacy_system/main.py` migra o `.db` antigo automaticamente ao subir).
3. Faça commit e `git push origin main`.
4. Os 3 serviços no Render (`legacy_system`, `broker`, `Wally`) farão deploy automático!
5. No **App Android (`carterinha_123_(1).apk`)**, coloque no campo *Link do servidor*:
   `https://legacy-system-cyc5.onrender.com`
