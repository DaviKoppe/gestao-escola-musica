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

## Contrato da API

| Operação | Requisição |
| --- | --- |
| Horários e exceções | GET, POST, PATCH e DELETE em `/horarios-professores/` e `/excecoes-disponibilidade/`, com ID nas alterações e exclusões |
| Consultar vagas | GET `/api/disponibilidade-professor/?professor=1&data=2026-12-21&tipo=experimental`. A gestão pode filtrar por aluno ou turma e curso |
| Prévia sem gravação | GET `/api/aulas/previa-recorrencias/?mes=2026-12` |
| Geração | POST `/api/aulas/gerar-recorrencias/` com `{"mes":"2026-12"}`. A operação repete a validação e responde 400 com `conflitos` se o mês não puder ser gravado integralmente |
| Encerrar série | PATCH `/recorrencias-aulas/{id}/` com `{"ativo":false}` |
| Alterar curso | PATCH `/api/alunos/{id}/` com `curso`. Se for exigida confirmação, reenviar com `confirmar_turmas` contendo exatamente os IDs apresentados |
| Realizar ou cancelar | PATCH `/aulas/{id}/` com `status` igual a `realizada` ou `cancelada`. DELETE também cancela. Para cancelar uma realizada, incluir `"confirmar_cancelamento": true` no JSON |
| Frequência | PATCH `/frequencias-aulas/{id}/` com `status` igual a `presente`, `falta` ou `pendente` |
| Efetivar | POST `/api/alunos/{id}/efetivar/` |

Cada gravação da agenda adquire um bloqueio consultivo transacional do PostgreSQL antes de validar. Há uma fila de gravações para a escola, inclusive durante a geração mensal. As consultas de disponibilidade não reservam vagas. Use a API nos processos de escrita. SQL direto e operações em massa do ORM podem ignorar as validações da aplicação.

Para repetir apenas os testes acadêmicos, execute `python manage.py test core.test_academico` em `backend` com PostgreSQL e permissão para criar banco de testes.
