# Controle de Escrituras – 1º Tabelionato de Notas de Toledo (v2)

Site (HTML/CSS/JS) + planilha Google Sheets como banco de dados + Google Apps Script como API.
**Entrada por usuário e senha. Sem 2FA, sem código por e-mail/SMS.**

```
backend/Code.gs      ← vai para o Apps Script da planilha
site/                ← index.html, style.css, app.js, logo.png (vai para o GitHub Pages)
tests/               ← testes automáticos (opcional)
.github/workflows/   ← publica a pasta site/ sozinho no GitHub Pages
itbi-service/        ← v2.8: serviço do ITBI automático (Railway) — veja GUIA_ITBI.md
```

> **Imagens:** `selo.png`, `selo-branco.png`, `logo.png` e `icon-192.png` foram recortadas do selo que aparece no cabeçalho do traslado da escritura. Se tiver o arquivo original do selo em melhor qualidade, é só substituir na pasta `site/`.

## 1. Planilha (use a CÓPIA para testar)

Aba "Controle de escrituras", cabeçalho na linha 3, dados a partir da linha 4. Colunas A–P **como já estão**:
FICHA · TIPO DE ESCRITURA · STATUS · CUSTAS · FUNREJUS · DATA DE LAVRATURA · DATA DE ASSINATURA · VÍDEO · DÉBITOS · ITBI/ITCMD · DATA LIMITE PGTO ITBI/ITCMD · PAGAMENTO ITBI/ITCMD · REGISTRO DE IMÓVEL · DATA LIMITE REGISTRO DE IMÓVEL · PAGAMENTO REGISTRO DE IMÓVEIS · OBSERVAÇÕES

**Coluna nova Q = PROTOCOLO.** Você não precisa criar: o título "PROTOCOLO" é criado sozinho no primeiro cadastro. As escrituras antigas ficam com o protocolo vazio.
O site também cria sozinho a aba **LOG** (quem adicionou/alterou o quê e quando). Os usuários e senhas **não** ficam na planilha.

## 2. Conectar o Apps Script à planilha

1. Abra a cópia da planilha › **Extensões › Apps Script**. Apague o conteúdo e cole `backend/Code.gs`. Salve (💾).
2. Rode a função **`testar`** (▶) e autorize. O Registro deve dizer a aba, a linha do cabeçalho (3) e quantas escrituras leu.
3. **Implantar › Nova implantação › App da Web** — Executar como: **Eu** · Quem tem acesso: **Qualquer pessoa**. Copie a URL `.../exec`.
4. **Criar o 1º administrador (só aqui no Apps Script):** no `Code.gs`, procure `criarAdminAgora`, troque `'admin'` e `'TROQUE-ESTA-SENHA'`, salve e rode **`criarAdminAgora`**. Depois **volte a linha ao original**.
5. Em `site/app.js`, no topo, cole a URL em `API_URL`.

Depois de qualquer mudança no `Code.gs`: **Implantar › Gerenciar implantações › ✏️ › Versão: Nova versão › Implantar** (a URL continua a mesma).

## 3. Usuários (tudo pelo site)

- Entrar: usuário + senha. O login vale 12 horas.
- O administrador clica em **Usuários** e cria usuário, muda perfil, desativa/ativa e redefine senha.
- Perfis: **admin** (tudo + usuários) · **editor** (lê, edita, adiciona) · **leitor** (só lê).
- Senha criada/redefinida por administrador é provisória (troca obrigatória no 1º acesso).

## 4. Publicar no GitHub Pages

1. **Settings › Pages › Source: GitHub Actions**. (Repositório **privado** só publica Pages em plano pago; no plano grátis o repositório precisa ser **Public** — não há dados nele, eles ficam na planilha.)
2. Aba **Actions › Publicar site › Run workflow**. Em ~1 min sai o endereço `https://SEU-USUARIO.github.io/NOME-DO-REPOSITORIO/`.
3. Toda mudança em `site/` publica sozinha.

## 5. Testes

- Apps Script (simulador): `node tests/itbi_quem_sou.test.js`
- Site no navegador com o simulador: `node tests/devserver.js` e abra `http://127.0.0.1:8080` (login `admin` / `senha123`).
- Serviço ITBI: veja `GUIA_ITBI.md`.

## 6. Novidades das versões

- **2.1–2.7:** histórico (LOG), visões salvas, filtros múltiplos, lista diária por e-mail com PDF, prazos do ITBI em dias úteis, copiar valores, painel de testes de visual.
- **2.9:** visual novo (guilloché em latão no topo, papel de registro, cartões com números que contam ao abrir, linhas que entram em sequência, janelas que deslizam, avisos com barra de tempo). Arquivo novo `site/animacoes.js`. Tudo desliga se o aparelho pedir "reduzir movimento". `app.js` não mudou.
- **2.8:** **ITBI automático** (botão no topo e dentro da ficha): lê matrícula e escritura, conferência humana, preenche a declaração no Portal do Contribuinte em modo teste. O `Code.gs` ganhou a ação `quem_sou` — **republique**. Guia completo em `GUIA_ITBI.md`.
