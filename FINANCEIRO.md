# AIDEAL · Integridade e rastreabilidade financeira

## Aplicação local

A partir de `backend/`, com o ambiente virtual ativo, confira o destino e o backup do PostgreSQL antes de migrar.

```powershell
python manage.py migrate --plan
python manage.py migrate
python manage.py atualizar_status_mensalidades
python manage.py runserver 127.0.0.1:8000
```

Em outro terminal, a partir de `frontend/`, execute `npm.cmd run dev`. O acesso continua por sessão e CSRF conforme [SEGURANCA.md](./SEGURANCA.md). Administrador e secretaria podem executar as operações abaixo. O professor não tem acesso financeiro. O Django Admin continua exclusivo para manutenção técnica.

A migration `0010_integridade_financeira` exige PostgreSQL. O usuário de migração precisa poder criar tabelas, restrições, função e trigger. A verificação inicial interrompe a migration e mostra contagens e IDs de exemplo se houver dados incompatíveis. Nesse caso, preserve os registros e encaminhe o diagnóstico ao responsável antes de qualquer alteração. A migration não grava auditoria retroativa. Depois da entrada em operação, a reversão da migration removeria o histórico e os recibos de idempotência. Não reverta sem um plano de preservação desses dados.

## Pagamentos

Use JSON e envie o cabeçalho HTTP `Idempotency-Key` em cada intenção de criação, inclusive nas quitações. Gere um UUID aleatório no cliente e mantenha-o até saber o resultado. São aceitos de 1 a 128 caracteres ASCII entre letras, dígitos, ponto, sublinhado, dois-pontos e hífen. A chave é global e vinculada à conta que fez a primeira requisição aceita.

| Método e caminho | Corpo |
|---|---|
| POST `/api/pagamentos/` | mensalidade, valor_pago e forma_pagamento. Opcionalmente data_pagamento e numero_nota |
| POST `/api/mensalidades/{id}/pagar/` | forma_pagamento, opcionalmente numero_nota. Sem valor_pago, quita o saldo atual. Com valor_pago, registra exatamente o valor informado |
| PATCH ou PUT `/api/pagamentos/{id}/` | Campos do pagamento, incluindo eventual mudança de mensalidade. Motivo opcional em motivo |
| DELETE `/api/pagamentos/{id}/` | Opcionalmente um objeto JSON com motivo |

Para conferir uma quitação, leia `GET /api/mensalidades/{id}/`, apresente `saldo_pendente` ao operador e mande esse valor como `saldo_confirmado` em vez de `valor_pago`. Exemplo de corpo para o endpoint de quitação após confirmação de R$ 90,00.

```json
{"forma_pagamento":"pix","numero_nota":"","saldo_confirmado":"90.00"}
```

O servidor confere o saldo sob bloqueio. Se outro operador já mudou o saldo, retorna 409 sem cobrar. Consulte o resumo atualizado e peça nova confirmação. A opção com valor explícito continua aceitando pagamentos parciais ou excedentes intencionais. Para datas retroativas informe o valor.

- Sucesso inicial devolve 201 com o pagamento e `resumo_mensalidade`. Diante de falha de rede, repita a chave e o mesmo corpo com os mesmos tipos e formatos, inclusive casas decimais e campos omitidos. A ordem das propriedades do JSON é indiferente. A mensalidade da URL integra a comparação.
- Um reenvio idêntico devolve 201, o recibo original e `Idempotency-Replayed: true`. A resposta é histórica mesmo que o pagamento tenha sido alterado, transferido ou excluído. Consulte o saldo atual novamente. Nenhum novo evento é criado.
- Chave ausente ou inválida devolve 400. Chave reservada por outra conta ou reutilizada com dados diferentes devolve 409. Uma transação desfeita não consome a chave. Para outro pagamento intencional, mesmo de valor igual, use nova chave.
- A interface mantém somente a chave da intenção em `sessionStorage`, separada por operador e mensalidade. Em caso de dúvida, consulte o histórico e repita com os mesmos dados na mesma aba. Fechar a aba pode descartar a chave. O formulário de inclusão no Admin usa uma chave oculta por abertura.
- A aplicação preserva recibos e eventos de auditoria. Proteja essas tabelas com os mesmos controles de acesso e backup aplicados às informações financeiras. Não inclua credenciais nem dados sensíveis nos campos livres.

## Histórico

`GET /api/auditoria-pagamentos/` e `GET /api/auditoria-pagamentos/{id}/` são somente leitura. Filtros combináveis da lista:

| Campo | Valor |
|---|---|
| pagamento, mensalidade, aluno | ID inteiro positivo. Transferências podem ser encontradas pela origem e pelo destino |
| data_inicio, data_fim | Datas inclusivas da operação em São Paulo, no formato AAAA-MM-DD |
| tipo | criacao, edicao, transferencia ou exclusao |

O ID e o nome de usuário do operador são copiados no momento da operação. A exclusão da conta não apaga a identificação. O motivo é opcional, até 500 caracteres. Eventos incluem os dados anteriores e posteriores quando aplicáveis. As escritas da API e do Admin identificam o responsável automaticamente. Código de manutenção que chame diretamente `Pagamento.save()` ou `delete()` deve fornecer `responsavel=usuario`. Sem autor informado no ORM, a identificação permanece vazia. A gravação ou exclusão em lote de pagamentos pelo gerenciador comum é bloqueada. A ação técnica do Admin audita cada exclusão.

## Efetivação, prévia e geração

- `POST /api/alunos/{id}/efetivar/` efetiva o experimental ativo com aula experimental realizada no curso, vínculos válidos e preço aplicável. O serviço verifica a realização também no Admin. A realização por si só mantém o cadastro e não cria cobrança. Usa o mês local da efetivação e preserva a cobrança existente. Repetir devolve `efetivado=false`. O PATCH de cadastro não efetiva. O Admin oferece uma ação explícita.
- `GET /api/mensalidades/previa/?mes=AAAA-MM` retorna a contagem em `elegiveis`, IDs e nomes em `alunos_elegiveis`, quantidade já existente, `pode_gerar` e `impedimentos` com aluno, nome e motivo. A consulta não altera dados.
- `POST /api/mensalidades/gerar/` recebe `{"mes":"2026-12"}`. A omissão usa a competência atual. A resposta inclui os mesmos alunos elegíveis da prévia, recalculados no momento da geração. A geração global refaz a validação dentro da transação. Qualquer impedimento bloqueia o lote inteiro com HTTP 400. O Admin restringe a geração aos selecionados. O preço personalizado prevalece sobre o padrão da modalidade. O padrão individual inicial continua sendo o do modelo. Uma turma sem preço padrão exige valor personalizado.
- Os cálculos usam `America/Sao_Paulo`. Dashboard e API calculam a situação na leitura. O painel continua por competência. O status persistido é recalculado nas alterações financeiras. Para sincronizar essa coluna também após a virada do dia, execute `python manage.py atualizar_status_mensalidades` após a meia-noite local. O comando não gera cobranças. Nenhum agendamento foi instalado.
