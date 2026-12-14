# MatCare — Vercel Edition

ERP odontológico individual, adaptado da versão local para **FastAPI + PostgreSQL (Neon)**. Interface HTML/CSS/JavaScript original e regras de negócio Python preservadas. O arquivo `local_app.py` mantém o servidor original e é também a fonte das regras compartilhadas.

## Atenção: demonstração, não uso clínico real

O arquivo SQLite recebido NÃO está neste pacote. Use um banco Neon novo e apenas registros fictícios. Esta adaptação não foi auditada independentemente nem validada para tratamento de dados de saúde reais, LGPD, disponibilidade ou obrigações clínicas. Não compartilhe senhas, credenciais, backups ou informações de pacientes. O ERP segue sendo de um único consultório, uma conta administrativa e uma cadeira; não é multi-tenant. A publicação real para uso comercial exige revisão de segurança, privacidade, contratos, backups e requisitos aplicáveis.

## 1. GitHub (Windows / PowerShell)

Extraia o ZIP, abra a pasta `matcare-vercel` no VS Code e confirme que `app.py`, `requirements.txt` e `vercel.json` estão na raiz. Crie um repositório vazio em https://github.com/new (nome sugerido `matcare`, privado recomendado, sem README inicial, sem .gitignore e sem licença inicial). Execute na raiz:

```powershell
git init
git add .
git status
git commit -m "feat: prepare MatCare for Vercel"
git branch -M main
git remote add origin https://github.com/SEU_USUARIO/matcare.git
git push -u origin main
```

Antes do commit, confira que não há `.env`, banco SQLite ou backup. Caso `origin` exista, use `git remote set-url origin URL`. Não envie o RAR original.

## 2. Criar o PostgreSQL no Neon

1. Acesse https://console.neon.tech/ e crie um projeto novo (nome `matcare-demo` sugerido).
2. Crie ou selecione um banco vazio no projeto e uma role proprietária com permissão para criar tabelas no schema `public` (a role padrão do projeto novo serve).
3. No painel, clique em **Connect**, selecione a branch, database e role. Habilite **Connection pooling** e copie a URI PostgreSQL completa, incluindo `sslmode=require` e outros parâmetros que o Neon fornecer. Utilize a URI, não o comando `psql`.
4. Não precisa executar SQL manualmente: no primeiro acesso à API, o MatCare cria as tabelas, configura a senha administrativa e, se habilitado, insere registros fictícios. Use exclusivamente uma base nova, não um banco compartilhado com outro app.

## 3. Importar na Vercel

Acesse https://vercel.com/new, conecte o GitHub e importe `matcare`. Selecione:

| Campo | Configuração |
|---|---|
| Project Name | matcare (ou outro disponível) |
| Framework Preset | FastAPI |
| Root Directory | `./` (raiz, onde está app.py) |
| Build Command | padrão, sem override |
| Install Command | padrão, sem override |
| Output Directory | padrão, sem override |
| Python Version | 3.12 (arquivo .python-version) |
| Production Branch | main |

Não selecione Vite, Next.js, nem configure npm, `dist`, uvicorn como comando de build ou servidor persistente. O runtime Python detecta `app.py`. `vercel.json` inclui os arquivos da interface e define o tempo máximo da função em 60 segundos.

## 4. Environment Variables

Cadastre os três valores abaixo no ambiente **Production** antes do deploy. Para Preview/Development use um banco separado, se desejar. Não use a mesma base para previews.

| Nome | Valor |
|---|---|
| DATABASE_URL | URI PostgreSQL copiada do Neon, sem aspas |
| MATCARE_ADMIN_PASSWORD | senha longa, exclusiva, de 12 a 256 caracteres |
| MATCARE_DEMO | `1` para dados fictícios; `0` para iniciar vazio |

A senha é usada apenas na inicialização da base e persistida como hash PBKDF2; alterar a variável posteriormente não troca a senha já configurada. Não divulgue o segredo; para rotação utilize administração do banco com segurança. O modo demo só semeia dados quando a base é inicializada pela primeira vez. Mudá-lo para 0 não apaga registros. Se quiser uma base limpa, crie um novo banco/branch isolado e configure a nova URI. A API não permite que o primeiro visitante escolha a senha.

Clique **Deploy**. Depois de aparecer **Ready**, clique em **Visit** e acesse a aplicação. Entre com a senha configurada. Alterações nas variáveis exigem um novo deploy (Deployments > Redeploy). O banco é persistente e não é recriado em cada publicação.

## 5. Validar o deploy

- Acesse a URL de produção e confira login e dashboard.
- Em modo demo, confira os seis procedimentos, quatro pacientes fictícios, despesas, estoque e atendimentos de exemplo.
- Crie um paciente fictício; atualize a página, saia e entre novamente; confirme que ele permanece.
- Crie um procedimento, associe insumos e conclua um atendimento de teste; confira a baixa de estoque, custo e indicadores.
- Teste o caixa, relatórios, projeção e download do backup.
- Não use números reais de telefone no WhatsApp de demonstração.
- Confirme que uma alteração no GitHub dispara novo deploy e os registros persistem.

## 6. Rodar localmente

### Versão original, offline

```powershell
py -3 local_app.py
```

URL: http://127.0.0.1:8765. Banco SQLite local novo criado automaticamente, senha configurada pela interface. `README_LOCAL.md` documenta as funcionalidades originais (alguns textos da interface foram atualizados para o modo web).

### Versão FastAPI, com SQLite local de teste

Use Python 3.12. Na raiz:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:MATCARE_ADMIN_PASSWORD = "SUA_SENHA_LOCAL_LONGA"
$env:MATCARE_DEMO = "1"
$env:MATCARE_DB = "$PWD\data\web-test.sqlite3"
.\.venv\Scripts\python.exe -m uvicorn app:app --reload --host 127.0.0.1 --port 8765
```

Abra http://127.0.0.1:8765. Sem `DATABASE_URL`, a API usa SQLite somente fora da Vercel. Para testar PostgreSQL localmente, defina `$env:DATABASE_URL` com a URI de um **banco Neon de teste isolado** antes de rodar Uvicorn. Não use a produção para desenvolvimento. Não é necessário Node.js.

### Testes

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

19 testes passaram no ambiente de preparação: 16 regras existentes + 3 testes novos de HTTP/autenticação, backup, limite de tentativas e tradução SQL. O teste HTTP usa SQLite local; o PostgreSQL remoto, o build Vercel e o envio real de WhatsApp não foram executados. Valide-os antes de depender do sistema.

## 7. WhatsApp, fiscal e CRO

O fluxo manual de mensagens permanece disponível. Para envio pela API oficial do WhatsApp, são necessárias credenciais próprias, modelos aprovados e consentimento adequado. Consulte `README_LOCAL.md` para `MATCARE_WA_TOKEN`, `MATCARE_WA_PHONE_ID`, `MATCARE_WA_VERSION` e as variáveis `MATCARE_WA_TEMPLATE_*`. Não configure essas variáveis para demonstração; não há disparos agendados automáticos. A parte fiscal é controle assistido, não emissão automática oficial; a central profissional registra obrigações e lembretes, sem integração automática com o CRO. Isso não foi alterado na adaptação.

## 8. Arquitetura e dados

- `app.py`: FastAPI e rotas web; sessões com token aleatório, hash armazenado no banco, expiração, CSRF e cookie HttpOnly/Secure em HTTPS; limite global de oito tentativas de login por 15 minutos.
- `database.py`: camada PostgreSQL para as consultas existentes, schema relacional, transações e lock transacional para preservar regras da cadeira e do estoque, backup SQLite exportável.
- `local_app.py`, `extension.py`, `compliance.py`: regras financeiras, operacionais e servidor local original.
- `clock.py`: horário de São Paulo para datas operacionais.
- `static/`: interface original.
- `requirements.txt`, `.python-version`, `vercel.json`: configuração de deploy.

A inicialização do schema é automática. O PostgreSQL é a fonte de verdade online; sessões não ficam em memória da função. A exportação autenticada gera SQLite compatível com a versão local, sem sessões; contém dados e hash da senha. Não há restauração online em um clique, nem importação automática do SQLite antigo. Para restauração online, prepare migração administrativa validada ou use os recursos de recuperação do provedor. Banco e sessão são compartilhados por requisições; o lock serializa o acesso, uma escolha adequada para o escopo de uma cadeira, mas não para operação de alta concorrência. O limite de tentativas é global e pode bloquear temporariamente o acesso legítimo.

## 9. Atualizações e erros

```powershell
git add .
git commit -m "fix: improve MatCare"
git push origin main
```

- Se não encontrar `app.py`, confira Root Directory.
- Se o login retorna erro 500, confira `DATABASE_URL`, permissões da role, `MATCARE_ADMIN_PASSWORD` e Runtime Logs. Não publique a URI nos logs ou prints.
- Se a URL pública pedir autenticação da Vercel, confira Settings > Deployment Protection. Mantenha proteção conforme o uso; se for uma demo pública, a própria aplicação continua exigindo senha.
- Se as alterações de env não forem refletidas, faça redeploy. Alterar a senha de inicialização não redefine senha existente.
- Não compartilhe o banco SQLite original ou backups de pacientes.

Documentação: https://vercel.com/docs/frameworks/backend/fastapi e https://neon.com/docs/connect/connect-from-any-app.
