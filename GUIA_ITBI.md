# ITBI automático — guia (v2.8)

Módulo novo do Controle de Escrituras. Lê a **matrícula** e a **escritura**, você **confere**, e um robô preenche a
**Declaração de Transação Imobiliária** no Portal do Contribuinte de Toledo. O site, a planilha e tudo que já existia continuam iguais.

```
site/itbi.js, site/itbi.css   ← novos (o app.js NÃO mudou)
site/index.html, site/sw.js   ← 3 linhas mudaram (carregar o itbi.js e liberar o endereço do serviço)
backend/Code.gs               ← 1 ação nova: quem_sou (republicar!)
itbi-service/                 ← o serviço novo (roda na nuvem, Railway)
```

## 1. Como funciona

1. No site: botão **ITBI automático** (ou dentro da ficha) → **Novo processo** → envia escritura + matrícula (e outros anexos, se tiver).
2. O serviço lê os PDFs (com OCR quando é imagem) e monta a proposta: imóvel, inscrição, compradores, CPF/CNPJ, percentuais, data, valor.
3. **Conferência** (obrigatória): você corrige o que precisar, marca o **principal responsável**, digita a **alíquota** igual à lista do portal e confirma os anexos.
4. **Testar no portal**: o robô entra, pesquisa o imóvel, confere os proprietários, adiciona compradores, preenche a transação, anexa e **para antes de "Confirmar Declaração"**. Ficam prints de cada etapa.
5. **Enviar de verdade** (só administrador, e só se `AUTO_SUBMIT=true`): digita ENVIAR → o robô repete e confirma. O protocolo aparece no processo.

Situações do processo: Recebido → Lendo documentos → Aguardando conferência → Conferido → Na fila do portal → Preenchendo →
Preenchido (teste) → Enviado. Também: Falhou, Cancelado, Precisa de uma pessoa (CAPTCHA/certificado) e **Conferir no portal se foi enviado**
(o sistema caiu durante o clique em Confirmar — nunca repete sozinho).

## 2. Regras que o sistema segue (e as que ele NÃO inventa)

- Compra e venda = 1 declaração com todos os compradores. Permuta = 2 declarações ligadas (imóvel 1 → parte 2; imóvel 2 → parte 1).
- Percentual só se a escritura disser ("em partes iguais", "70% e 30%"…). Único comprador = toda a fração. **Nunca** 50% pelo estado civil.
- A soma dos percentuais tem que bater com a **fração transmitida** (venda parcial: ex. 50%).
- Companheiro(a) **anuente** e **representantes/administradores** não viram compradores.
- Data = a do **começo da escritura**, nunca a de hoje.
- **Não escolhe alíquota**, não calcula imposto, não escolhe o principal.
- Divergência entre escritura e matrícula (inscrição, nº da matrícula, vendedor ≠ proprietário) **bloqueia** até você conferir.
- Mesma declaração já enviada em outro processo → envio bloqueado (não duplica).

## 3. Implantação (uma vez)

**a) Code.gs** — cole o novo `backend/Code.gs` no Apps Script e **republique** (Implantar › Gerenciar › ✏️ › Nova versão).

**b) Serviço no Railway** (precisa da sua conta; pode gerar cobrança — confira o plano antes):
1. Suba a pasta `itbi-service/` num repositório **privado** do GitHub.
2. Railway › New Project › Deploy from GitHub › escolha o repositório (ele usa o `Dockerfile` sozinho).
3. Em **Volumes**, crie um volume montado em `/data` (é onde ficam banco, PDFs e prints, criptografados).
4. Em **Variables**, cadastre (veja a tabela abaixo). **Nunca** coloque senha no código nem no chat.
5. Em **Settings › Networking**, gere o domínio (ex.: `https://itbi-toledo.up.railway.app`). Teste abrindo `…/saude`.

**c) Site** — no topo do `site/itbi.js`, cole o endereço do serviço em `ITBI_API_URL`. Envie `index.html`, `sw.js`, `itbi.js` e `itbi.css` ao GitHub.
Se o serviço tiver domínio próprio (não `.up.railway.app`), troque também no `index.html` (linha Content-Security-Policy).

**d) Conferir o portal real (recomendado antes do 1º teste)** — algumas partes estavam borradas nas capturas (formulário do comprador,
botão de anexo). No Railway (aba Shell) ou num computador com as variáveis do portal:
`python -m app.portal.mapear --inscricao 75363` → gera `mapa_portal/` com prints e a lista de campos. **Não preenche nem envia nada.**
Ajuste `app/portal/seletores.json` se algum campo tiver outro nome.

### Variáveis do serviço

| Variável | Para quê | Exemplo |
|---|---|---|
| `APPS_SCRIPT_URL` | conferir o login do site | `https://script.google.com/macros/s/…/exec` |
| `SITE_ORIGEM` | só o seu site pode chamar o serviço | `https://seu-usuario.github.io` |
| `DOCS_CHAVE` | criptografa PDFs e prints | gere com o comando do `.env.exemplo` |
| `PORTAL_USUARIO` / `PORTAL_SENHA` | login do cartório no portal | (só no painel do Railway) |
| `AUTO_SUBMIT` | libera o envio definitivo | `false` (comece assim) |
| `PERMUTA_ENVIO_LIBERADO` | envio real de permuta | `false` até confirmar a regra |
| `MODO_PORTAL` | `simulacao` = não abre navegador | `portal` |
| `DATA_DIR` | pasta do volume | `/data` |
| opcionais | `PORTAL_TIMEOUT_MS` (30000), `MAX_ARQUIVO_MB` (25), `RETER_DIAS` (180), `MAX_TENTATIVAS` (3), `PORTAL_SELETORES` | |

## 4. Acompanhar

- No site: lista de processos, histórico de cada um (quem fez o quê), prints do portal e documentos.
- No Railway: aba **Logs** (CPF/CNPJ e senhas saem mascarados) e `GET /saude` (mostra a fila).
- Se cair no meio: a tarefa volta sozinha para a fila. Se caiu **durante a confirmação**, o processo fica "Conferir no portal" e um administrador resolve.

## 5. Testes

`cd itbi-service && pip install -r requirements.txt && python -m pytest -q` — 42 testes: leitura (texto e escaneado), CPF/CNPJ,
PF/PJ, casal 50/50, 70/30, venda parcial, sem percentual, permuta, anuente, regras, fluxo completo com o **portal simulado**,
CAPTCHA, layout mudado, proprietário diferente, queda durante a confirmação, retomada, duplicidade, tela do site (Chromium).
`node tests/itbi_quem_sou.test.js` — ação nova do Code.gs no simulador do Apps Script.

**Não testado:** o portal real da prefeitura (o robô só rodou no simulador feito a partir das capturas), o Railway de verdade e o Google de verdade.
Os seus PDFs reais foram usados só para ajustar a leitura e **não** estão nos testes nem no código.

## 6. O que já foi conferido no portal real (10/12/2026)

Login, pesquisa do imóvel, janela do comprador, dados da transação, anexos e o botão "Confirmar Declaração" (que **nunca** foi clicado).
- **"% de compra" = "Porcentagem do imóvel"** (1 a 100): confirma a regra usada aqui.
- **"Aliquota" não é um percentual:** as opções são **Normal**, **Financiado** e **Normal e Financiado**. O robô só preenche **Normal** por enquanto; se a escritura cita financiamento, ele pede para você escolher e faz a declaração manual.
- Depois da lupa, o portal mostra o **nome do comprador** do cadastro e o robô confere com a escritura.
- **Anexos: máximo de 10 MB cada.**
- Falta ver: a mensagem que aparece **depois** de confirmar (para pegar o número do protocolo).

## 7. Pendências para confirmar com a prefeitura

1. Permuta: confirmar as 2 declarações (ordem, valores, anexos) antes de ligar `PERMUTA_ENVIO_LIBERADO`.
2. Qual data o portal quer em "Data da transação" (o sistema usa a do começo da escritura).
3. Anexos exigidos de verdade (o portal lista comprovante de endereço, RG e CPF do comprador).
4. Se a prefeitura/Equiplano permite uso de robô no portal.

## Imóvel RURAL (10/12/2026)
- Urbano: ITBI Online › Declaração. **Rural: Protocolo › Abertura de Processos** (`#/stpProcessos/abertura`).
- O robô escolhe o caminho pelo campo "Cadastro do imóvel" da conferência (Imóvel urbano / Imóvel rural). No rural não precisa de inscrição.
- Valores fixos (podem ser trocados no `.env`): RURAL_ASSUNTO (Solicitação Depto da Receita), RURAL_DESCRICAO (Solicitação de guia de ITBI), RURAL_REQUERENTE_DOC (CNPJ do cartório), RURAL_CONTATO_NOME/TELEFONE/EMAIL/CELULAR.
- Anexos: escritura e matrícula. Teste para antes de **Gravar**; o envio real segue as mesmas travas do urbano.
- Campos conferidos no portal real em 10/12/2026 (ids: #codigoEntidade, #idTipoProcesso, #aceitouInstrucoes, #descricao, #manterSigilo, #documento, #codigoPessoa, #nome, #enderecoAssuntoMesmoDoRequerente, #nomeContato, #telefoneContato, #emailContato, #celularContato, anexo igual ao ITBI, #gravar). reCAPTCHA é invisível (não pede clique). "Gravar" nunca foi clicado: a mensagem de sucesso ainda não foi vista.

## Depois do envio (print real de 10/12/2026)
- "Confirmar Declaração" abre **"Confirmação de valores declarados"** (Valor total + Editar valores / Confirmar envio). O robô confere o valor total com a declaração e só então clica **Confirmar envio**.
- Depois vem **"Declaração inserida com sucesso ... Procotolo nº 20261210140139"** (14 dígitos; o portal escreve "Procotolo").
- O robô coloca o protocolo na **ficha** (coluna PROTOCOLO) pelo Apps Script, com o login de quem autorizou, e sugere a data limite (+1 mês) se estiver vazia. Nunca troca um protocolo que já esteja na ficha. Permuta (2 protocolos): à mão.
- As opções dos campos do portal carregam depois da tela: o robô espera elas aparecerem.

## Escreventes (11/12/2026)
- Ao abrir um ITBI é obrigatório escolher o escrevente: Alessandra, Rafael ou Daniela (lista em `db.ESCREVENTES` e `ESCREVENTES` no itbi.js).
- Só o ITBI da **Alessandra** vai para a planilha (protocolo na ficha). Rafael e Daniela: protocolo e guia ficam no robô, na aba **"ITBI de outros escreventes"** (cartão na tela inicial).
- Os dados ficam no computador do robô (`itbi-service/dados`). Pendência: cópia de segurança automática (Google Drive).

## Robô busca a guia (11/12/2026)
- Dias úteis, 8h–18h, de `CONSULTA_GUIA_HORAS` em `CONSULTA_GUIA_HORAS` (padrão 3h), o robô consulta os processos ENVIADOS sem guia. Só lê o portal.
- Urbano: ITBI Online › Pesquisa pelo protocolo (#protocoloDeclaracao). Situações vistas: Aguardando análise, Deferido (botão `button#download` na coluna Guia), Indeferido (motivo na coluna Justificativa).
- Rural: Protocolo › Pesquisa de Processos (pública): #numeroProcesso, #exercicio, #documento (CNPJ do cartório; se não achar, CPF do login do portal), #buscar. A guia vem numa ocorrência "Guia anexa" com clipe.
- Deferido/guia: baixa e anexa como "Guia de pagamento". Indeferido: registra o motivo e para de olhar. Se não conseguir baixar, avisa para baixar à mão.
- Botões: "Consultar guia agora" e "Já enviei à mão: informar protocolo" (o robô passa a acompanhar e não envia de novo).
- O clique real em "Download" e no clipe ainda não foi feito pelo robô: o primeiro caso real confirma.
