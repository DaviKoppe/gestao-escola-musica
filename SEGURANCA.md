# AIDEAL · Segurança e primeiro acesso

## Instalação local

O backend usa o usuário nativo do Django, grupos reservados, sessões no PostgreSQL e proteção CSRF. O frontend chama a API pela mesma origem. O projeto foi verificado com Python 3.12 e Django 6.0.11, atualizado de 6.0.4.

Em uma instalação nova, configure as variáveis descritas em `backend/.env.example` no ambiente ou em `backend/.env`. Gere uma chave aleatória exclusiva com um gerenciador de segredos. Preserve a chave e os dados de conexão de instalações existentes. Mantenha o arquivo local fora do Git. Use uma conta do PostgreSQL com permissão de criação de banco apenas no ambiente de testes, pois a suíte cria uma base temporária.

A partir da raiz, em PowerShell, com o ambiente virtual já criado e o banco de destino configurado, execute os comandos abaixo. Confira o destino e o plano antes de migrar uma instalação existente.

```powershell
backend\.venv\Scripts\python.exe -m pip install -r requirements.txt
Set-Location backend
.\.venv\Scripts\python.exe manage.py migrate --plan
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py criar_administrador
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

A migration `core.0009_seguranca` cria as tabelas de vínculo e limitação de login e os grupos `aideal:administrador`, `aideal:secretaria` e `aideal:professor`. Nenhum aluno, professor ou usuário recebe permissões automaticamente. Se um desses nomes já estiver em uso por contas existentes, revise a colisão antes da migração. A reversão remove as novas tabelas e preserva os grupos. Faça backup antes de migrar.

Execute `criar_administrador` em terminal interativo privado. A senha é solicitada duas vezes, sem eco, validada e armazenada pelo Django como hash. O comando só permite iniciar a administração quando não há administrador operacional ativo com senha utilizável. Contas adicionais são criadas em **Contas**. O sistema impede rebaixar ou desativar o último administrador e não oferece exclusão física de usuários.

Para o React, em outro terminal a partir da raiz, use `Set-Location frontend`, `npm.cmd ci` em uma instalação nova e `npm.cmd run dev`. Abra o endereço local do Vite. O proxy preserva o Host para que o Django valide a origem. A variável antiga `VITE_API_URL` não é utilizada. Se a porta do Django mudar, ajuste o destino em `frontend/vite.config.js`.

## Acesso

| Operação | Administrador | Secretaria | Professor |
|---|---|---|---|
| Dashboard, financeiro, multas e pagamentos | Gestão | Gestão | Negado |
| Configuração financeira geral | Leitura e alteração | Leitura | Negado |
| Alunos, professores, cursos e turmas | Gestão existente | Gestão existente | Consulta vinculada |
| Aulas | Gestão | Gestão | Consulta própria |
| Horários, exceções e disponibilidade | Gestão | Gestão | Gestão própria |
| Recorrências | Gestão | Gestão | Negado |
| Frequências | Consulta e alteração | Consulta e alteração | Consulta e alteração próprias |
| Contas e redefinição administrativa | Gestão | Negado | Negado |
| Alteração de senha própria | Sim | Sim | Sim |
| Django Admin | Negado | Negado | Negado |

Uma conta de professor precisa de um vínculo único com um professor ativo. A lista de alunos inclui participantes das turmas e aulas desse professor, inclusive registros de frequência anteriores. Apenas identificador e nome do aluno são retornados no cadastro. A agenda omite observações livres. O professor registra a frequência das próprias aulas individuais e coletivas e gerencia os próprios horários em `/disponibilidade`. A criação, a remarcação e o cancelamento das aulas continuam restritos à gestão.

A inativação da conta ou do professor impede o acesso nas próximas requisições. O backend consulta o perfil e o vínculo a cada requisição. O React revalida a sessão ao abrir ou recuperar o foco. A alteração da senha própria preserva a sessão atual e invalida as demais. A redefinição administrativa invalida as sessões anteriores. O histórico de mudanças financeiras pertence à Família 02. O operador autenticado está em `request.user`.

A manutenção técnica usa uma conta separada com `is_staff` e `is_superuser` sem grupos operacionais. Quando necessária, crie essa conta em terminal privado com `python manage.py createsuperuser`. O Django Admin não disponibiliza os cadastros de usuários e grupos. Mantenha o acesso técnico restrito na infraestrutura.

## Contrato HTTP

Use JSON. Primeiro consulte `GET /api/auth/csrf/`. O Axios lê o cookie `csrftoken` e envia `X-CSRFToken` a cada escrita. O token gira no login. A sessão fica em cookie HttpOnly. Não armazene senhas ou identificadores de sessão no armazenamento do navegador.

| Método | Caminho | Dados |
|---|---|---|
| GET | `/api/auth/csrf/` | Define o cookie CSRF |
| POST | `/api/auth/login/` | username, senha |
| GET | `/api/auth/me/` | Devolve conta, perfil, vínculo e permissões |
| POST | `/api/auth/logout/` | Encerra a sessão |
| POST | `/api/auth/alterar-senha/` | senha_atual, senha |
| GET e POST | `/api/contas/` | Criação com username, senha, perfil, nome e ativo opcionais, professor obrigatório para docente |
| GET e PATCH | `/api/contas/{id}/` | Consulta ou edita dados, perfil, vínculo e ativo |
| POST | `/api/contas/{id}/redefinir-senha/` | senha |
| GET | `/api/alunos/{id}/`, `/api/professores/{id}/` | Consulta individual conforme vínculo |

Os valores de perfil são `administrador`, `secretaria` e `professor`. O campo professor recebe o identificador do cadastro. Respostas 401 indicam ausência de sessão válida ou falha de login, 403 indicam bloqueio de permissão ou CSRF e 404 oculta objetos fora do vínculo. O limite compartilhado entre processos e entre os logins técnico e operacional é de oito tentativas por nome e sessenta por endereço remoto em cinco minutos, incluindo sucessos. O excesso retorna 429. O banco mantém chaves derivadas e contadores com expiração. O próximo login limpa registros expirados.

As rotas HTML `/dashboard/`, `/pagar/{id}/`, `/aluno/{id}/historico/` e `/aluno/{id}/efetivar/`, além de Swagger, seus esquemas e ReDoc, estão desativadas no Django. O React não dependia delas. O dashboard oficial usa `/api/dashboard/`. A efetivação legada por GET saiu de operação. O fluxo financeiro unificado de efetivação segue pendente em outra família.

## Preparação da hospedagem

O roteiro de homologação com dados fictícios e os limites do Render Free estão em [DEPLOY.md](DEPLOY.md).

- Defina `AIDEAL_ENV=production` explicitamente. O modo de produção força a depuração desligada, redireciona HTTP para HTTPS e exige cookies seguros. Use uma `SECRET_KEY` exclusiva e aleatória com pelo menos 50 caracteres, entregue pelo cofre do provedor. Configure `ALLOWED_HOSTS` com nomes exatos separados por vírgulas e as variáveis de banco no serviço. Nunca envie segredos ao Vite ou aos logs.
- Publique o conteúdo de `frontend/dist` após o build. Sirva o React com fallback para `index.html` apenas nas rotas da interface. Encaminhe ao Django os prefixos `/api/`, `/aulas/`, `/turmas/`, `/frequencias-aulas/`, `/recorrencias-aulas/`, `/horarios-professores/`, `/excecoes-disponibilidade/` e, se habilitado, `/admin/`. Preserve a distinção entre a página React `/aulas` e a API `/aulas/`. Não normalize as barras entre elas.
- Preserve Host, Origin, cookies e o cabeçalho CSRF. Desabilite o cache compartilhado das respostas autenticadas. Use uma origem HTTPS única. CORS permanece fechado. Em produção, o Django inclui somente as origens HTTPS dos hosts configurados em `CSRF_TRUSTED_ORIGINS`.
- O reconhecimento de `X-Forwarded-Proto` vem desligado. Habilite `TRUST_PROXY_HTTPS=1` somente se o provedor confirmar que o proxy substitui o cabeçalho recebido, informa o protocolo real e impede acesso direto ao backend. Sem essa garantia, termine TLS no servidor apropriado e valide o esquema recebido pelo Django. Teste redirecionamentos antes de abrir o acesso.
- O limitador usa `REMOTE_ADDR`. Se a hospedagem apresentar um endereço compartilhado, configure no provedor a identificação confiável do cliente e limites adicionais na borda. Verifique o volume de logins da escola. Evite confiar diretamente em cabeçalhos fornecidos pelo navegador.
- HSTS começa com uma hora, sem incluir subdomínios nem solicitar preload. Os avisos W005 e W021 são esperados. Avalie essas opções somente após confirmar HTTPS permanente nos domínios afetados.
- Execute `python manage.py collectstatic --noinput` no ambiente de implantação. Sirva `backend/staticfiles/` em `/static/` pelo serviço de arquivos ou proxy. Revise `python manage.py check --deploy` com a configuração efetiva, valide os cookies no navegador e teste o acesso dos três perfis antes da abertura.
- Em homologação, execute `python manage.py test core`, `python manage.py makemigrations --check --dry-run`, `python -m pip check`, o build e o lint do frontend. Use banco isolado para a suíte.
