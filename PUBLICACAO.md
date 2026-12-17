# Matcare 1.5 — Vercel + Neon (sem Railway)

O frontend, a API Python e o domínio ficam na Vercel. O Neon armazena os dados e as sessões. Não há necessidade de deixar um computador ligado, instalar o projeto na máquina do avaliador ou criar uma conta Railway.

## 1. Atualize o repositório

Faça um backup da pasta. Extraia o ZIP na raiz de seu repositório, substituindo os arquivos. Preserve a pasta .git. Se você chegou a utilizar a edição Railway, remova somente os arquivos antigos Dockerfile e .dockerignore, que não são necessários. Remova também qualquer função antiga em api/ que conflite com a nova api/matcare.py. Não suba dados locais, backups ou arquivos .env.

Antes do push, configure o Neon e a senha conforme os próximos passos. Quando estiver pronto:

```bash
git status
git add .
git commit -m "feat: Matcare Vercel e Neon"
git push
```

## 2. Use o Neon que já existe

Na Vercel, abra o projeto Matcare > Settings > Environment Variables. Se o Neon já está conectado a este projeto, confira se DATABASE_URL ou POSTGRES_URL existe no ambiente Production. Não é necessário criar outro projeto Neon.

Se não existir, acesse o painel Neon, use Connect no banco desejado e copie a connection string (preferencialmente a pooled, com SSL). Cadastre como DATABASE_URL na Vercel, no ambiente Production. Não compartilhe a string de conexão nem cole no GitHub.

A aplicação cria as tabelas em um esquema isolado chamado matcare_demo por padrão, dentro do banco já existente. Nenhuma tabela do esquema public será alterada. Dados de versões SQLite ou de outras tabelas do Neon não são migrados automaticamente; a demonstração começa em seu próprio esquema. A credencial do Neon deve ter autorização para criar esse esquema e suas tabelas. Não use um esquema com dados de pacientes para uma demonstração pública.

## 3. Escolha sua senha

Ainda em Settings > Environment Variables, adicione ou ajuste:

| Nome | Valor |
|---|---|
| DATABASE_URL | String de conexão Neon (se já existir, mantenha; POSTGRES_URL também é aceito). |
| MATCARE_ACCESS_PASSWORD | Senha de demonstração criada por você, de 12 a 256 caracteres. |
| MATCARE_DEMO | 1 |
| MATCARE_DB_SCHEMA | matcare_demo |
| MATCARE_PUBLIC_ORIGINS | O endereço HTTPS de produção da Vercel, sem barra final, ex.: https://seu-matcare.vercel.app. |

Selecione Production. Marque a senha e a string de conexão como Sensitive se a opção estiver disponível. Não use prefixos NEXT_PUBLIC_, VITE_ ou similares.

A senha é lida apenas pelo backend. O sistema não oferece criação pública de conta e aceita apenas a senha cadastrada. Após mudar a senha no painel, faça um novo deploy de produção; as sessões anteriores deixam de funcionar no novo deploy. Não há necessidade de alterar ou excluir nenhum dado do banco.

MATCARE_DEMO=1 preenche um esquema novo com dados fictícios apenas uma vez. Mudá-la posteriormente não apaga os dados.

## 4. Faça o deploy

O vercel.json já define Framework Other, saída static e a função Python api/matcare.py. Na Vercel, confirme Root Directory na raiz do projeto e Framework Preset Other. O projeto utiliza requirements.txt e Python 3.12.

Envie o commit da etapa 1. Em Deployments, verifique se o deploy de produção está Ready. Caso tenha alterado as variáveis depois do deploy, clique nos três pontos do deploy e escolha Redeploy. Não use o link temporário de preview para compartilhar.

Em Settings > Deployment Protection, mantenha protegidos os previews e endereços antigos de deploy; permita o acesso ao domínio de produção de demonstração sem exigir conta Vercel. Compartilhe apenas o domínio de produção configurado em MATCARE_PUBLIC_ORIGINS.

## 5. Teste no endereço da Vercel

1. Acesse o domínio de produção em uma janela anônima.
2. Deve aparecer a tela pedindo a senha, não criação pública de conta.
3. Use MATCARE_ACCESS_PASSWORD. No primeiro login o Neon poderá precisar despertar e o esquema será criado e preenchido.
4. Abra a agenda, estoque, financeiro e relatórios. Cadastre um paciente fictício, conclua um teste de atendimento e recarregue.
5. Abra o mesmo link no celular, usando dados móveis, e confirme que os dados estão presentes.
6. Envie o link e, em mensagem separada, a senha.

Se desejar testar a resposta da API antes de entrar, acesse /api/matcare?route=session no domínio. Deve retornar {"configured":true,"authenticated":false,"csrf":null} sem estar autenticado. A conexão com o banco é aberta ao realizar login; esse endpoint isoladamente não comprova a conexão Neon.

## 6. Troca de senha

Vercel > Settings > Environment Variables > MATCARE_ACCESS_PASSWORD > Edit > Save > Deployments > Redeploy (Production).
Teste em uma janela anônima. A senha antiga não deve funcionar no endereço de produção atualizado. Proteja ou remova implantações antigas para que não fiquem acessíveis com valores antigos de configuração. Ao terminar a demonstração, altere a senha novamente. Não altere MATCARE_DB_SCHEMA ou a URL do banco para trocar senha.

## Se algo não funcionar

- 404 em /api/matcare?route=session: confirme api/matcare.py na raiz do repositório, vercel.json, Framework Other e redeploy.
- 403: confira se MATCARE_PUBLIC_ORIGINS é exatamente o domínio usado, com https:// e sem caminho final.
- 503: confirme DATABASE_URL, MATCARE_ACCESS_PASSWORD (pelo menos 12 caracteres), e redeploy.
- 500 no login: confira Runtime Logs da função na Vercel, se a Neon connection string está correta, se o usuário tem permissão para criar o esquema, e se o banco está ativo.
- Lentidão: consulte os logs/Server-Timing e configure a região da função próxima à região do compute Neon. A primeira abertura após inatividade pode demorar devido ao cold start.

## Dados e segurança

A senha compartilhada concede acesso administrativo ao mesmo ambiente. Use apenas pacientes e dados fictícios, sem conectar credenciais de WhatsApp/fiscal reais. A autenticação não substitui os controles necessários para um sistema clínico em produção. O botão de backup online exporta JSON; recuperação do PostgreSQL é administrada pelo Neon. O modo local ainda funciona com SQLite por python app.py (sem variáveis cloud).

## Validação

Testes locais: 25 aprovados, incluindo autenticação HTTP, rotação de senha, cadastro, estoque, relatórios e exportação; a lógica SQL de PostgreSQL também tem testes de tradução. Cinco testes de integração com PostgreSQL real exigem MATCARE_TEST_POSTGRES_URL, não disponível no ambiente em que o pacote foi preparado. O fluxo .github/workflows/tests.yml executa todos os testes com PostgreSQL 16 em GitHub Actions, sem tocar no Neon. Faça o teste de login no endereço real antes de encaminhar a terceiros. Não foi realizado deploy em sua conta.
