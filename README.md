# Matcare — Vercel + Neon (1.5)

**Publicar, escolher ou trocar senha e compartilhar:** consulte [PUBLICACAO.md](PUBLICACAO.md). A edição online não depende de Railway. As instruções abaixo são referentes ao modo local e às funcionalidades mantidas.

# Matcare 1.3 — gestão odontológica individual

ERP web local para uma clínica com **uma cadeira e uma única dentista, também gestora**. Interface própria em português, responsiva, verde-petróleo, marfim e verde clínico. O projeto não depende de internet, npm, frameworks externos ou serviços de IA.

## 1. Instalação (Windows)

1. Extraia `Matcare-v1.3.zip` em uma pasta de sua preferência, por exemplo `C:\Projetos\matcare`.
2. Instale Python 3.10 ou superior pelo site oficial: https://www.python.org/downloads/ — na instalação marque a opção **Add Python to PATH**, se disponível.
3. Abra a pasta extraída. Clique duas vezes em `iniciar.bat`. Ou abra a pasta no VS Code e execute, no terminal:

```powershell
py -3 app.py
```

Se `py` não estiver disponível, use `python app.py`.

4. Acesse `http://127.0.0.1:8765` se o navegador não abrir automaticamente.
5. No primeiro acesso, escolha uma senha de no mínimo 10 caracteres. O banco começa vazio. Configure os dados do consultório em Configurações.
6. Mantenha a janela do terminal aberta enquanto utiliza o Matcare. Para parar: Ctrl+C.

### macOS / Linux

```sh
cd matcare
python3 app.py
```

Não é necessário instalar dependências com pip. Caso a porta 8765 esteja ocupada:

```powershell
py -3 app.py --port 8766
```

## 2. Primeiros passos no sistema

1. **Configurações:** nome da clínica, responsável, dias trabalhados, minutos disponíveis, meta mensal de lucro e saldo inicial do caixa.
2. **Procedimentos:** preço, custo direto estimado e tempo total de cadeira por atendimento. Para tratamentos com múltiplas sessões, modele o valor e custo de cada sessão para evitar duplicidade.
3. **Custos e despesas:** registre despesas fixas e variáveis independentes dos procedimentos, recorrência, início e fim. Não conte duas vezes os mesmos insumos, taxas ou comissões.
4. **Pacientes:** cadastre dados mínimos necessários.
5. **Agenda:** selecione paciente e procedimento. O sistema carrega valores e duração do cadastro, permitindo ajustar antes de concluir. Sobreposições são bloqueadas no servidor. Ao concluir, preço, horário e outros custos ficam bloqueados; correções de quantidade de materiais recalculam o custo de consumo e movimentam apenas a diferença.
6. **Caixa:** registre valores efetivamente recebidos ou pagos. Para parcelas, lance cada entrada quando recebida, vinculando ao atendimento correspondente. Não há pagamento automático.
7. **Visão geral:** acompanhe resultado, contribuição faltante, estimativa de equilíbrio pela agenda e alertas.
8. **Metas e simulações:** escolha mês completo ou adicional ao já realizado/agendado; altere despesas e meta, informe demanda máxima por procedimento e simule quantidades. Use a sugestão automática ou ajuste manualmente. Há também cálculo de preço de referência e custo da hora clínica.
9. **Relatórios:** confira DRE gerencial, desempenho, média mensal de produção nos três meses anteriores e projeção de seis meses com os agendamentos registrados. Exporte CSV ou imprima.
10. **Orçamentos e retornos, estoque, equipamentos e evoluções:** acompanhe propostas, datas de retorno, estoque com baixa por atendimento, validade, manutenção e anotações clínicas textuais.

## 3. Como os cálculos funcionam

Todos os valores monetários são persistidos em centavos inteiros. Os procedimentos concluídos registram o preço, custo e tempo daquele atendimento; editar o catálogo não muda o passado.

- Receita realizada = soma de valores dos atendimentos concluídos no mês.
- Margem de contribuição = receita realizada menos custos diretos estimados dos atendimentos.
- Compromissos = ocorrências de despesas fixas e variáveis independentes no mês selecionado.
- Resultado gerencial = margem de contribuição menos compromissos de todo o mês, mesmo antes de seus vencimentos.
- Contribuição faltante para equilíbrio = máximo entre zero e compromissos menos margem realizada.
- Contribuição faltante para meta = máximo entre zero e compromissos + meta de lucro menos margem realizada.
- Data de equilíbrio = primeiro dia em que a margem acumulada realizada cobre os compromissos do mês; previsão considera apenas os atendimentos futuros já agendados. Custos ou preços incorretos prejudicam o resultado.
- Quantidade isolada necessária = arredondamento para cima da contribuição faltante dividida pela margem unitária positiva.
- Combinação sugerida = heurística gulosa por margem de contribuição/hora, limitada à demanda informada e minutos de cadeira disponíveis. Não garante uma solução ótima ou viável se os limites forem insuficientes. Não recomenda tratamentos; use apenas procedimentos clinicamente indicados.
- Capacidade estimada = dias da semana configurados × minutos diários. Não considera férias, feriados, intervalos, horas já transcorridas no dia ou bloqueios especiais. Agenda pode superar a capacidade planejada sem sobrepor horários; a taxa pode exceder 100%.
- Fluxo de caixa = saldo inicial + entradas efetivas − saídas efetivas. A data do saldo inicial deve anteceder os movimentos. Não confunda com receita realizada; compromissos não viram saídas automaticamente.
- Projeção = agenda futura existente e recorrência cadastrada. Não é uma previsão estatística de procura nem um fluxo de caixa futuro.
- Precificação = (custo direto + rateio proporcional ao tempo de cadeira) / (1 − margem desejada − taxas adicionais percentuais). Taxas já incluídas nos custos não devem ser novamente informadas.
- Recorrência mensal e anual usa o dia original, limitado ao último dia do mês quando necessário. Início e término são inclusivos. Alterar uma despesa recorrente recalcula também meses passados; para preservar histórico de reajustes, encerre a recorrência antiga e crie outra.

## 4. Banco, backup e segurança

O banco é criado automaticamente em `data/matcare.sqlite3`, sem registros iniciais. A senha é armazenada usando PBKDF2-HMAC-SHA256 com salt aleatório. Sessões em memória expiram em 12 horas; servidor aceita apenas localhost. Há proteção CSRF e validação de entradas, mas **não há auditoria de segurança independente**.

Backup: em Configurações, clique em **Baixar backup SQLite**. Para restaurar, encerre o servidor, guarde uma cópia do banco atual e substitua `data/matcare.sqlite3` pelo backup (renomeado corretamente). Reinicie. O backup contém dados pessoais e hash de senha, por isso deve ser guardado em local protegido. Use criptografia de disco e controle de acesso do sistema operacional. O banco não é criptografado pela aplicação. Não coloque a pasta do banco em repositório público.

Para testar a demonstração separadamente, defina outro caminho para o banco antes de executar:

```powershell
$env:MATCARE_DB = "$PWD\data\demo.sqlite3"
$env:MATCARE_DEMO = "1"
py -3 app.py
```

Para voltar ao banco padrão em outro terminal ou após parar o servidor: `Remove-Item Env:MATCARE_DB; Remove-Item Env:MATCARE_DEMO`. Nunca use o modo de demonstração com o banco real.

## 5. Estrutura

```text
matcare/
  app.py             # servidor HTTP, SQLite, API e regras de negócio
  extension.py       # estoque integrado, WhatsApp e fiscal
  static/
    index.html       # estrutura HTML
    app.js           # interface, formulários e simuladores
    style.css        # identidade visual responsiva
    favicon.svg      # marca vetorial
  compliance.py       # registro profissional, obrigações e pagamentos
  tests/             # testes financeiros e das integrações
  ROTEIRO_DEMO.md    # roteiro de gravação
  iniciar.bat        # inicializador Windows
  README.md          # documentação
```

Testes automatizados (sem dependências):

```powershell
py -3 -m unittest discover -s tests -v
```

## 6. Escopo e limitações

Esta é uma versão funcional de avaliação para avaliação local, não um produto clínico certificado ou pronto para implantação comercial. Evoluções textuais não substituem prontuário completo, assinatura digital, odontograma ou validação dos requisitos profissionais e de proteção de dados. O registro de auditoria é básico. A agenda, o financeiro e os simuladores são operacionais, mas a transmissão fiscal direta, envio de WhatsApp sem ação da gestora, conciliação bancária automática, convênios, IA, portal do paciente, previsão por aprendizagem de máquina, arquivos clínicos e publicação em nuvem não estão implementados. Antes de cadastrar pacientes reais, revise segurança, privacidade, backups, política de retenção, conformidade e requisitos da prática odontológica. Não exponha este servidor diretamente na internet.


## 7. Atualização de uma instalação anterior

Feche o servidor e baixe um backup em Configurações antes de substituir arquivos. Extraia a versão 1.3 em outra pasta. Copie **somente** seu banco `data/matcare.sqlite3` da versão anterior para `data/` da nova pasta com os servidores encerrados; conserve a versão antiga como segurança. Ao iniciar, as novas tabelas e colunas são criadas automaticamente. Não há baixa retroativa de atendimentos antigos: seus custos são preservados como outros custos; ao configurar fichas técnicas, retire do campo de outros custos os materiais que já estavam embutidos nele, para não duplicá-los. Não altere atendimentos históricos para incluir materiais já descontados manualmente. Teste primeiro em uma cópia.

## 8. Estoque e consumo real

- Cadastre os materiais em Estoque, com unidade consistente (un, g, ml, etc.), quantidade e custo unitário.
- Em Procedimentos, preencha outros custos diretos sem incluir os materiais cadastrados na ficha. Informe a quantidade padrão de cada material (zero não integra a ficha). O custo do catálogo é atualizado quando o preço unitário do estoque muda.
- Na Agenda, selecione o procedimento. A ficha é copiada para o atendimento, sem baixa antecipada. Altere quantidades, inclusive de itens não previstos, conforme necessário. O custo unitário dos itens do atendimento é registrado no momento da inclusão; alterações posteriores no catálogo não reescrevem esse valor.
- Ao mudar a situação para Concluído e salvar, o estoque é baixado na mesma transação. Saldo insuficiente impede a conclusão. Faltas e cancelamentos não movimentam materiais.
- Para corrigir um atendimento concluído, edite as quantidades. Só a diferença é debitada ou devolvida; os indicadores financeiros refletem a correção. Consulte o histórico de movimentações em Estoque. A devolução por correção representa ajuste de registro, não reutilização física de material descartável.

## 9. WhatsApp e retornos

No cadastro do paciente, registre telefone com DDD, autorização para contato (após obtê-la) e, quando clinicamente indicado, intervalo de retorno em meses, ou data manual. A conclusão de um atendimento atualiza a última visita e, se houver intervalo configurado, calcula a próxima data. Zero mantém o retorno manual. Remova a autorização quando revogada.

A tela WhatsApp e retornos gera sugestões a partir da agenda e dos registros: confirmação de agendamento futuro, lembrete da véspera, lembrete do dia, pós-atendimento (1 a 14 dias depois), falta (até 14 dias), retorno recomendado (até 7 dias antes, inclusive atrasados) e orçamento com acompanhamento vencido. Atualize a fila para recalcular. A mensagem não identifica o procedimento ou diagnóstico. Revise as sugestões para não contatar o paciente em excesso.

Clique em **Abrir WhatsApp**, revise e envie no aplicativo/Web, depois clique **Marcar enviada**. Abrir a conversa não equivale a enviar. Dispensar remove a sugestão daquela ocorrência. A chave por evento/data/horário evita reapresentar o mesmo registro de contato. Não há envio agendado em segundo plano nem confirmação de entrega/leitura. Sem internet o restante do ERP continua disponível.

### Envio direto opcional via WhatsApp Cloud API

A integração por API requer conta WhatsApp Business Platform, número configurado, token com permissão de envio e modelos aprovados em português do Brasil (pt_BR). Configure uma versão da Graph API suportada pela sua conta. No PowerShell, antes de iniciar:

```powershell
$env:MATCARE_WA_TOKEN = 'SEU_TOKEN'
$env:MATCARE_WA_PHONE_ID = 'SEU_PHONE_NUMBER_ID'
$env:MATCARE_WA_VERSION = 'vXX.0' # substitua pela versão suportada
$env:MATCARE_WA_TEMPLATE_CONFIRM = 'confirmacao_agendamento'
$env:MATCARE_WA_TEMPLATE_REMINDER = 'lembrete_vespera'
$env:MATCARE_WA_TEMPLATE_TODAY = 'lembrete_dia'
$env:MATCARE_WA_TEMPLATE_FOLLOWUP = 'pos_atendimento'
$env:MATCARE_WA_TEMPLATE_MISSED = 'reagendamento'
$env:MATCARE_WA_TEMPLATE_RECALL = 'retorno_recomendado'
$env:MATCARE_WA_TEMPLATE_QUOTE = 'acompanhamento'
py -3 app.py
```

Use modelos com corpo textual e parâmetros posicionais nesta ordem: confirmação/véspera = nome, clínica, data, horário; dia = nome, clínica, horário; demais = nome, clínica. Exemplo de confirmação: `Olá, {{1}}! Aqui é da {{2}}. Seu atendimento está marcado para {{3}}, às {{4}}. Pode confirmar sua presença?` Para cada tipo, obtenha a aprovação do modelo correspondente. O botão **Enviar API** requer confirmação da gestora; a API pode cobrar por mensagens. A aceitação pela API não comprova entrega. Em caso de timeout, consulte o WhatsApp Manager antes de repetir para evitar duplicação. Não há webhook nem teste com uma conta real. Não grave token no código, no Git ou em gravações de tela. Documentação: https://www.postman.com/meta/whatsapp-business-platform/request/o65u5m5/send-message-template-text

## 10. Fiscal — emissão assistida

A tela Fiscal oferece duas filas independentes: Receita Saúde, por cada entrada financeira vinculada a atendimento, e NFS-e, por atendimento concluído. É uma lista de apoio, não uma determinação de obrigatoriedade: confirme regime, tomador, pagador, competência, ISS, regras locais e eventuais agrupamentos com a contabilidade. Não há geração ou transmissão de documento válido pelo Matcare. Abra o portal oficial, faça a emissão e só então registre o número oficial no ERP. Para cancelamento de documento emitido, cancele primeiro no portal e registre o motivo. O sistema impede duplicar uma pendência ativa para a mesma fonte e bloqueia alterações financeiras relevantes de recebimentos vinculados a documentos ativos. O CPF do paciente é opcional; o CPF do pagador, se diferente, deve ser preenchido no portal.

- Receita Saúde: https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/pagamento/carne-leao/manual — para dentistas que prestam serviço como pessoa física, a IN RFB 2.240/2024 prevê recibo a cada pagamento. A NFS-e não necessariamente elimina essa obrigação.
- NFS-e: https://www.nfse.gov.br/EmissorNacional — confirme o enquadramento. A integração direta exige credenciais e validação fiscal; documentação oficial: https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual

## 11. Demonstração e testes

Veja `ROTEIRO_DEMO.md`. Use apenas dados fictícios e, para WhatsApp, seu próprio número de teste. Não envie mensagens nem emita documentos fiscais reais durante o vídeo. Os testes automatizados cobrem regras financeiras, baixa/correção de estoque, insuficiência de saldo, autorização de contato, deduplicação, envio simulado via API e registros fiscais. O navegador local foi bloqueado pelo ambiente de testes; a interface não foi validada ponta a ponta no navegador. O sistema ainda requer avaliação de segurança e conformidade antes de dados reais.

## 12. CRO e obrigações profissionais (1.2)

- Abra **CRO e obrigações** e edite o registro profissional: UF (RJ por padrão), inscrição PF, inscrição PJ se aplicável e data da última conferência. Os dados são declarados pela usuária, não são verificados pelo Conselho.
- Use os links oficiais para conferir boletos, anuidades, certidões e prazos. Para 2027 e exercícios futuros, consulte https://anuidade.cfo.org.br/; não há valores ou vencimentos oficiais pré-preenchidos. Não foi localizada API pública documentada para consulta de débitos ou emissão de boletos.
- Cadastre cada anuidade, parcela, taxa, certidão ou licença como uma obrigação, com vencimento, valor e antecedência do lembrete. Documentos sem custo podem ter valor zero. As parcelas são registradas separadamente; não se deve cadastrar a anuidade integral e suas parcelas simultaneamente.
- As obrigações monetárias entram no cálculo gerencial de compromissos fixos pelo mês de vencimento. Não as duplique em Despesas. Registre o pagamento somente após realizá-lo; a saída no Caixa é criada na data efetiva. Reabrir estorna o lançamento vinculado. O pagamento não é efetuado pelo ERP.
- O painel mostra lembretes quando o aplicativo está aberto. Exporte o arquivo ICS e importe em uma agenda de sua escolha para acompanhar prazos externamente; a entrega de alertas depende do aplicativo de calendário. Reexporte após alterações, revisando eventos já importados para evitar duplicação. Não há envio automático em segundo plano.
- Fontes: https://cro-rj.org.br/anuidade ; https://cro-rj.implanta.net.br/ServicosOnline/ ; https://servicos-online.cfo.org.br/ ; https://anuidade.cfo.org.br/

## 13. Interface 1.2

Menu reorganizado, tooltips por página e por campo, detalhes opcionais recolhidos, mensagens de WhatsApp expansíveis e busca de materiais na ficha técnica. A ajuda abre por foco, clique ou mouse. Alertas de ação permanecem visíveis. O acesso normal não exibe controles de demonstração. O roteiro de vídeo permanece na documentação, separado da interface. A apresentação comercial está polida, mas o projeto não passou por auditoria de segurança ou homologação fiscal/odontológica.

**Validação da versão 1.2:** 16 testes Python aprovados; sintaxe JavaScript verificada; renderização de templates das 16 telas com dados do servidor e teste HTTP de criação de acesso, cadastro de obrigação, pagamento e integração financeira aprovados. O ambiente bloqueou a navegação do Chromium ao servidor local, portanto a interação visual completa ainda deve ser validada em um computador de uso.


## 14. Desempenho e inicialização (1.3)

A autenticação mantém o algoritmo PBKDF2-SHA256 com 600.000 iterações, sem alteração de senha ou conversão de registros. Depois da autenticação, a tela inicial solicita apenas os dados que usa (agenda de hoje, indicadores e alertas). Os demais cadastros e históricos são carregados ao abrir outro módulo ou o formulário de atendimento; projeções e histórico financeiro são consultados apenas em Relatórios. Os dados continuam atualizados após alterações. Índices SQLite para datas são criados automaticamente na primeira inicialização.

A interface indica a verificação de senha e a abertura do painel. Em caso de demora persistente, encerre todos os servidores antigos, extraia o ZIP para uma pasta local (evite pastas de sincronização de nuvem), utilize a URL local e execute, no PowerShell:

```powershell
$env:MATCARE_PERF = "1"
py -3 app.py
```

O terminal mostra tempo de processamento e tamanho de resposta para autenticação e carregamento. Não registra senhas, informações clínicas ou tokens. Para desligar o diagnóstico: encerre o servidor e execute `Remove-Item Env:MATCARE_PERF`.

**Validação:** 19 testes Python passaram, além de teste HTTP de configuração, login, logout, painel, relatórios e controle de acesso. Teste JavaScript com transporte simulado revisou a ordem de carregamento e os templates das 16 telas. Não foi possível executar o teste visual completo porque o executável real do Chromium não está instalado neste ambiente. Em um banco sintético com 3.000 pacientes, 15.000 atendimentos, 10.000 evoluções e 25.000 registros de auditoria, a resposta inicial aproximada caiu de 16,5 MB (todos os dados e relatórios) para 4,8 KB (painel). Tempos e ganhos reais dependem da máquina e do banco. O primeiro acesso a outros módulos pode carregar mais dados; o cálculo de relatórios foi adiado, não removido.
