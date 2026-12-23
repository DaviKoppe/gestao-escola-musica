# Agenda e integridade acadêmica

## Atualização do banco

A migration `core.0011_integridade_academica` substitui a unicidade por data atual pela chave de recorrência e data original. Faça backup antes de migrar. A reversão para 0010 pode falhar se duas ocorrências da mesma série tiverem sido remarcadas para a mesma data em horários distintos. A reversão também perderia as novas informações de cancelamento e origem.

Não havia registro confiável da data anterior de uma remarcação. Mesmo uma aula na mesma terça-feira da série pode ter vindo de outra semana. A migration mantém `data_original` nula nas aulas antigas. A prévia e a geração bloqueiam o mês inteiro quando uma série abrangida tiver origem desconhecida. Para localizá-las no shell do Django, consulte `Aula.objects.filter(recorrencia__isnull=False, data_original__isnull=True).values("id", "recorrencia_id", "data")` após importar `Aula` de `core.models`.

Confira os registros originais com a secretaria. Uma eventual reconciliação por migration deve usar somente evidências comprovadas. Se a origem for irrecuperável, a gestão pode desativar a série e iniciar outra após conferir todas as aulas já agendadas. Nenhuma dessas operações apaga o histórico. Não gere novamente períodos já atendidos por uma série antiga sem revisar também remarcações e cortesias.

A migration cria as frequências individuais ausentes como pendentes, exceto quando o status já indica falta. Preserva as existentes. A composição atual da turma não prova a presença dos alunos no passado. Não há reconstrução automática de frequências coletivas antigas.

## Operação

- Em **Disponibilidade**, selecione o professor, cadastre os inícios semanais e gerencie datas extraordinárias ou bloqueios. O professor vê apenas a própria agenda. A escola funciona de segunda a sábado. Resolva os registros indicados nas mensagens antes de retirar uma disponibilidade em uso.
- Em **Alunos**, marque **Cadastro experimental** para cadastrar sem mensalidade inicial. Em **Aulas**, selecione o tipo da aula, o aluno, o professor e o horário. Uma aula experimental dura 30 minutos e não altera a situação cadastral de um aluno regular.
- A gestão marca a aula realizada. O professor registra a frequência em **Minha agenda**. Para alunos experimentais ativos, a gestão confirma a efetivação em **Aulas**. Confira a cobrança da competência atual em **Mensalidades**. Cancelar uma aula preserva o histórico e não desfaz pagamentos ou mensalidades.
- A mudança de curso fica bloqueada enquanto existirem aulas agendadas incompatíveis, inclusive coletivas, ou recorrências individuais ativas. Resolva as pendências e tente de novo. O formulário pede confirmação das turmas a desvincular. As demais matrículas da turma permanecem.
- O Admin técnico restringe aulas, frequências, turmas, professores e recorrências à consulta. O curso de um aluno existente é alterado pela API. A ação técnica de efetivação exige a mesma aula experimental realizada do curso atual.

### Telas de gestão

- **Alunos** permite consultar inativos e abrir o histórico de aulas, frequências e cobranças. Ao cadastrar, selecione o curso e uma turma ativa para iniciar na modalidade coletiva. Para alunos existentes, use **Turmas** para alterar vínculos. A modalidade acompanha as turmas ativas.
- Em **Turmas**, selecione curso, professor e horário semanal. A opção **Aulas e frequências** conserva os participantes registrados em cada data.
- **Aulas** abre na grade semanal do professor selecionado ou na lista em telas pequenas. Use a data para navegar até uma semana. Na lista, limpe os filtros para consultar todas as datas. As vagas são consultadas para a duração escolhida e verificadas novamente ao agendar. Na remarcação, o servidor consulta vagas para os participantes originais. O domingo permanece indisponível.
- Em **Recorrências**, cadastre a série individual ou coletiva, consulte a prévia e confira as novas datas e cortesias. A geração é global por competência. Encerre séries com histórico para interromper a geração.
- Em **Minha agenda**, o professor consulta seus alunos, turmas e horários e registra frequências. A gestão controla a situação da aula e a efetivação.

### Da primeira aula à geração

Na grade, escolha uma vaga semanal para aula regular e marque **Aula recorrente**. Confirme a vigência. A primeira aula fica agendada e vinculada à série. As demais datas são apenas previsões até a confirmação da geração mensal, que abrange todas as séries elegíveis da escola.

Para uma aula avulsa já agendada, abra os detalhes e escolha **Configurar recorrência semanal**. Se houver uma série ativa correspondente ao aluno ou turma, horário e data, confirme o vínculo com ela. Criar uma série separadamente não associa automaticamente aulas avulsas. Sem o vínculo, a primeira data coincidente pode bloquear a geração do mês por conflito.

Na prévia, confira os conflitos e a quantidade de ocorrências previstas. Confirme a geração e abra a semana correspondente na agenda. Remarcar uma aula preserva sua data original e a classificação de cortesia. Encerrar ou ajustar o fim de uma série mantém as aulas já gravadas.

## Contrato da API

| Operação | Requisição |
| --- | --- |
| Primeira aula recorrente | POST `/aulas/` aceita o objeto opcional `repeticao` com `data_inicio` e `data_fim` opcional ou `serie` com o ID da série existente. A criação da aula e o vínculo são atômicos |
| Vincular avulsa | POST `/aulas/{id}/recorrencia/` recebe o conteúdo de `repeticao` diretamente. Disponível à gestão para aula regular agendada em horário semanal. O professor recebe apenas o indicador `recorrente` em sua agenda |
| Alunos inativos | GET `/api/alunos/?ativo=false` para a gestão. Por padrão, a gestão recebe ativos. O professor mantém a consulta restrita aos alunos autorizados |
| Vagas de remarcação | GET `/api/disponibilidade-professor/?professor=1&data=2026-12-23&remarcacao=10` para a gestão. O ID da aula agendada identifica a reserva que será substituída e os participantes originais |
| Horários e exceções | GET, POST, PATCH e DELETE em `/horarios-professores/` e `/excecoes-disponibilidade/`, com ID nas alterações e exclusões |
| Consultar vagas | GET `/api/disponibilidade-professor/?professor=1&data=2026-12-21&tipo=experimental`. A gestão pode filtrar por aluno ou turma e curso |
| Prévia sem gravação | GET `/api/aulas/previa-recorrencias/?mes=2026-12`. O campo `ocorrencias` detalha as propostas válidas, com série, nome, professor, data, hora e cortesia. Verifique `pode_gerar` e `conflitos` antes de confirmar |
| Geração | POST `/api/aulas/gerar-recorrencias/` com `{"mes":"2026-12"}`. A operação repete a validação e responde 400 com `conflitos` se o mês não puder ser gravado integralmente |
| Encerrar série | PATCH `/recorrencias-aulas/{id}/` com `{"ativo":false}` |
| Alterar curso | PATCH `/api/alunos/{id}/` com `curso`. Se for exigida confirmação, reenviar com `confirmar_turmas` contendo exatamente os IDs apresentados |
| Realizar ou cancelar | PATCH `/aulas/{id}/` com `status` igual a `realizada` ou `cancelada`. DELETE também cancela. Para cancelar uma realizada, incluir `"confirmar_cancelamento": true` no JSON |
| Frequência | PATCH `/frequencias-aulas/{id}/` com `status` igual a `presente`, `falta` ou `pendente` |
| Efetivar | POST `/api/alunos/{id}/efetivar/` |

Cada gravação da agenda adquire um bloqueio consultivo transacional do PostgreSQL antes de validar. Há uma fila de gravações para a escola, inclusive durante a geração mensal. As consultas de disponibilidade não reservam vagas. Use a API nos processos de escrita. SQL direto e operações em massa do ORM podem ignorar as validações da aplicação.

Para repetir apenas os testes acadêmicos, execute `python manage.py test core.test_academico` em `backend` com PostgreSQL e permissão para criar banco de testes.

## Agendamento retroativo e conflitos na geração mensal

Para cadastrar uma aula anterior ao dia local da escola, confirme o aviso na agenda. A API exige o booleano `confirmar_retroativo` igual a `true` no JSON de criação em `POST /aulas/`. A aula permanece agendada, com frequência pendente. A confirmação não dispensa as validações normais.

A prévia considera todas as séries ativas na competência. Confira a data original nos detalhes da aula recorrente. Uma aula avulsa no mesmo horário não comprova que ela pertence à série.

- Para uma avulsa regular agendada compatível, abra **Ver detalhes da aula**, escolha **Configurar recorrência semanal** e confira a série antes de confirmar.
- Se a avulsa já foi realizada, preserve o registro e as frequências. Quando a série ainda não tem aulas vinculadas e deve começar depois dessa aula, edite o início da vigência em **Recorrências** para a primeira data realmente prevista. Confira a contagem de cortesias antes de gerar.
- Se já houver ocorrências vinculadas, remarcações ou dúvida sobre a origem, solicite revisão do histórico pela coordenação. Não cancele aulas realizadas para liberar a geração. Se a programação mudou, encerre a série e configure somente as datas futuras necessárias, conferindo as aulas já reservadas.

Consulte a prévia novamente. Qualquer conflito bloqueia a geração de todo o mês.
