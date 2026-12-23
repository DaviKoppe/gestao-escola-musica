# Gestão Musical no Render Free

**Homologação somente com dados fictícios.** Execute este roteiro apenas após autorização. O primeiro sincronismo de um Blueprint já cria recursos e inicia a implantação. Nunca importe o banco local de desenvolvimento. O endereço da aplicação será público, com autenticação nas operações.

## Arquitetura

Um Web Service Docker e um PostgreSQL externo ao contêiner na mesma região. O primeiro estágio do [Dockerfile](Dockerfile) usa Node 24, `npm ci` e `npm run build`. O estágio Python 3.12 executa `collectstatic` com uma chave descartável e sem conexão ao banco. A imagem final usa UID sem privilégios e contém o backend, o build em `/app/ui` e os estáticos em `/app/staticfiles`. [.dockerignore](.dockerignore) limita o contexto aos arquivos necessários. Não adicione segredos a `frontend/src` ou `public`. Tudo que o Vite compila é público.

Gunicorn atende na porta do Render com um processo e duas threads. WhiteNoise serve `/assets/`, a marca e `/static/`, inclusive o Admin, sem outro serviço. O Django entrega `index.html` nas rotas exatas de [App.jsx](frontend/src/App.jsx) listadas em [hosted.py](backend/config/hosted.py). Atualize ambos ao criar páginas. `/aulas` e `/turmas` são páginas. `/aulas/` e `/turmas/` continuam no DRF. Mantenha as barras finais da API. Consultas desconhecidas não recebem o React.

O navegador usa URLs relativas, uma origem HTTPS e sessões no PostgreSQL. O React já envia `X-CSRFToken`. A sessão é HttpOnly, ambos os cookies são Secure e SameSite=Lax. O JavaScript precisa ler o cookie CSRF. CORS permanece fechado. Veja [SEGURANCA.md](SEGURANCA.md).

## Antes de criar recursos

1. Confira os [limites Free](https://render.com/docs/free) e a disponibilidade no workspace. O serviço dorme após 15 minutos sem tráfego e pode demorar a retomar. São 750 horas mensais compartilhadas. O disco local é efêmero. Não configure pings de manutenção.
2. O PostgreSQL Free tem 1 GB, expira **30 dias após a criação** e não oferece backups gerenciados. Registre a data de expiração e reserve uma janela anterior para exportar e testar a restauração. Use somente uma base fictícia. Não dependa da disponibilidade depois do prazo.
3. Confirme que os nomes em [render.yaml](render.yaml) são inéditos e que a região admite ambos os planos. Um nome em uso pode apontar para um recurso existente. Se necessário, ajuste o nome do banco também em `fromDatabase`. Não aceite substituição por plano pago. Verifique franquias de build, transferência e limites de gastos.
4. Valide a revisão aprovada com os testes abaixo. Disponibilize-a no repositório ligado ao Render somente com autorização. Guarde o identificador da revisão para rollback.

## Criação no painel após autorização

1. Use **New → Blueprint**, conecte o repositório e escolha a branch aprovada e `render.yaml` na raiz. Confira o [formato do Blueprint](https://render.com/docs/blueprint-spec). Desative o sincronismo automático do Blueprint para controlar mudanças de infraestrutura. O serviço usa `autoDeployTrigger: "off"` para publicações posteriores.
2. Verifique o resumo antes de aplicar. Deve haver apenas um Web Service Docker Free e um Postgres Free em `virginia`, sem disco, cron ou worker adicional. O banco inicia com `ipAllowList: []`, bloqueando acessos externos.
3. Forneça `SECRET_KEY` no campo secreto solicitado. Gere uma chave aleatória exclusiva com pelo menos 50 caracteres em um gerenciador de senhas. Guarde-a para os reinícios. O gerador padrão do Blueprint pode produzir apenas 44 caracteres. Não reutilize a chave de desenvolvimento.
4. Após a aprovação, aplique o Blueprint e acompanhe o primeiro deploy. Não sobrescreva o comando Docker. Confira a URL HTTPS atribuída, o status de `/healthz`, as migrations e o primeiro acesso. Nas próximas versões, use o deploy manual da revisão aprovada.

### Variáveis do serviço

| Variável | Como configurar |
| --- | --- |
| `AIDEAL_ENV` | `production`. O início da imagem força esse modo e o Django força `DEBUG=False`. |
| `SECRET_KEY` | Segredo obrigatório informado no painel, `sync: false`. Nunca usar prefixo `VITE_`. |
| `DATABASE_URL` | Injetada pelo Blueprint via `connectionString` interna. Formato `postgresql://USUARIO:SENHA@HOST:5432/BANCO`. Use a URL do painel com os caracteres especiais codificados. Em produção o padrão é `sslmode=require`. |
| `RENDER_EXTERNAL_HOSTNAME` | Fornecida pelo Render. Na ausência de `ALLOWED_HOSTS` define o host aceito e a origem CSRF HTTPS. |
| `ALLOWED_HOSTS` | Omita no Blueprint. Se necessário, informe os hosts reais exatos em minúsculas, separados por vírgula, sem esquema, porta, barra ou curinga. Inclua o domínio usado pela sonda. As origens CSRF são derivadas desses hosts. |
| `TRUST_PROXY_HTTPS` | `1` somente atrás do proxy que termina TLS, substitui o protocolo recebido e impede acesso direto ao processo. Django reconhece `X-Forwarded-Proto: https`. Preserve Host e Origin. |
| `PORT` | Fornecida pelo Render. Gunicorn escuta em `0.0.0.0`, com padrão 10000. |

A conexão interna usa a rede privada e TLS com certificado próprio do Render. `require` exige criptografia e não garante a identidade do host. Consulte [conexões do Render Postgres](https://render.com/docs/postgresql-creating-connecting). Para desenvolvimento mantenha [backend/.env.example](backend/.env.example), `DB_*` e o proxy Vite. `DATABASE_URL` tem precedência quando preenchida. Nunca deixe a conexão administrativa no `.env`.

### Migrations e disponibilidade

O [pre-deploy](https://render.com/docs/deploys) é pago. [start.sh](start.sh) verifica o build e a configuração, executa `python manage.py migrate --noinput` em cada inicialização e só depois executa Gunicorn. Migrations já aplicadas não rodam de novo. Uma falha encerra o processo. Evite implantações simultâneas e mantenha um único serviço executando migrations. A versão anterior pode continuar recebendo tráfego durante o processo. Prefira mudanças aditivas compatíveis com as duas versões.

`GET /healthz` e HEAD respondem 204 quando `SELECT 1` funciona e 503 sem detalhes em falha do banco. Apenas essa rota dispensa redirecionamento interno para que uma [sonda do Render](https://render.com/docs/health-checks) não aceite um 301 como prova de acesso ao banco. O acesso público deve usar HTTPS. Os logs do Django resumem categoria e status. Erros de migration são genéricos. Para diagnóstico use `showmigrations` e `migrate --plan` no acesso restrito. Não publique URLs privadas, cookies, tracebacks ou dados de formulários.

## Primeiro administrador operacional

O plano gratuito não fornece terminal do serviço. Utilize uma máquina administrativa confiável com a mesma revisão, Python 3.12, ambiente virtual e dependências do projeto. Não é necessário copiar a chave do serviço.

1. Após as migrations, no painel do PostgreSQL, abra a lista de acesso externo somente para o IP público administrativo atual com máscara `/32`. Nunca libere `0.0.0.0/0`. Use uma conexão de rede confiável e a **URL externa** completa do banco fictício. Prefira `sslmode=verify-full` com a cadeia de confiança configurada no cliente. O acesso externo requer TLS.
2. Abra um PowerShell descartável na raiz, sem transcrição. O exemplo lê a URL de forma oculta, desliga o carregamento de `.env` e gera uma chave temporária apenas para o processo administrativo. Confirme no painel o banco e o host antes de prosseguir.

```powershell
Set-Location backend
$env:PYTHON_DOTENV_DISABLED = "1"
$env:AIDEAL_ENV = "production"
$env:ALLOWED_HOSTS = "admin.invalid"
$env:SECRET_KEY = (.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(64))")
$env:DATABASE_URL = [System.Net.NetworkCredential]::new("", (Read-Host "URL externa do banco fictício" -AsSecureString)).Password
if (-not $env:DATABASE_URL) { throw "URL obrigatória" }
try {
    .venv\Scripts\python manage.py showmigrations
    if ($LASTEXITCODE) { throw "Falha ao consultar migrations" }
    .venv\Scripts\python manage.py migrate --check
    if ($LASTEXITCODE) { throw "Migration pendente ou conexão inválida" }
    .venv\Scripts\python manage.py criar_administrador
    if ($LASTEXITCODE) { throw "Administrador não criado" }
} finally {
    Remove-Item Env:DATABASE_URL, Env:SECRET_KEY -ErrorAction SilentlyContinue
}
```

3. Digite um usuário fictício e uma senha forte exclusiva no prompt. O comando impede um segundo administrador inicial ativo. Não há senha padrão, conta automática ou endpoint de inicialização. Entre por `/login` e gerencie as demais contas por `/contas`. O administrador operacional não tem privilégios de `/admin/`.
4. Mesmo se falhar, feche o terminal, limpe a área de transferência e remova a regra temporária no painel. Confira que a lista externa voltou a ficar vazia. Se uma credencial for exposta, rotacione-a e revalide a conexão do serviço.

## Aceite da implantação

- Confirme certificado, redirecionamento HTTP para HTTPS, ausência de loop, `/healthz` 204 e `/static/admin/css/base.css` 200. Confira a política do [proxy confiável do Django](https://docs.djangoproject.com/en/6.0/ref/settings/#secure-proxy-ssl-header) antes de abrir o ambiente. Se o proxy não garantir o protocolo, suspenda a abertura e corrija a terminação TLS.
- Em janela privativa, abra `/aulas`, entre por `/login`, recarregue `/dashboard` e `/cursos`. Confira cookies e ausência de requisições para localhost. Crie um curso fictício como administrador e verifique o POST 201 com CSRF. Em ambiente isolado teste um POST sem token e outro de origem indevida. Ambos devem retornar 403.
- Teste secretaria e professor. Confirme a restrição de contas, finanças e agendas. Faça logout, recarregue e confira `/api/auth/me/` 401. `/api/inexistente/` deve retornar 404. O limitador de login usa `REMOTE_ADDR`. Observe possíveis 429 compartilhados atrás do proxy sem confiar em IPs fornecidos pelo navegador.
- `check --deploy` avisa `security.W005` e `security.W021`. HSTS fica em uma hora, sem estender aos subdomínios e sem preload. Só ampliar após garantir HTTPS permanente em todo o domínio sob controle da escola.

## Backup e restauração de ensaio

Use um cliente PostgreSQL compatível com a versão do servidor e um destino local isolado da mesma versão. Interrompa escritas durante a comparação. Abra apenas o IP administrativo pelo tempo da exportação e use a conexão externa com TLS. No exemplo PowerShell, substitua os campos em maiúsculas, escolha um arquivo novo fora do repositório em armazenamento cifrado e informe senhas apenas nos prompts. Não execute se houver variáveis de conexão herdadas de outro ambiente.

```powershell
$arquivo = "CAMINHO_SEGURO\homologacao-AAAAMMDD-HHMM.dump"
$origem = "host=HOST_EXTERNO port=5432 dbname=BANCO_HML user=USUARIO_HML sslmode=verify-full"
pg_dump -W --dbname=$origem --format=custom --no-owner --no-acl --file=$arquivo
if ($LASTEXITCODE) { throw "Falha na exportação" }
pg_restore --list $arquivo
if ($LASTEXITCODE) { throw "Arquivo ilegível" }
Get-FileHash -Algorithm SHA256 -LiteralPath $arquivo
```

`verify-full` exige uma autoridade certificadora confiável configurada via `PGSSLROOTCERT` ou pelo cliente. Registre o hash, a versão do servidor e a revisão da aplicação junto ao backup. Compare o hash antes da restauração. A listagem do arquivo não substitui o ensaio. Feche o acesso externo após registrar os totais de origem.

```powershell
createdb -h 127.0.0.1 -p 5432 -U OPERADOR_LOCAL -W -T template0 gm_restauro_isolado
if ($LASTEXITCODE) { throw "Use um banco novo e vazio" }
pg_restore -h 127.0.0.1 -p 5432 -U OPERADOR_LOCAL -W -d gm_restauro_isolado --single-transaction --exit-on-error --no-owner --no-acl $arquivo
if ($LASTEXITCODE) { throw "Falha no restauro" }
```

Execute as consultas abaixo na origem e no destino com `psql`. Compare os resultados. Verifique também os vínculos de uma turma, as frequências, o histórico de pagamentos e os valores do dashboard na mesma competência. Aponte uma cópia isolada da aplicação para o destino com chave própria, execute `migrate --check` e valide o login. Nunca rode a suíte ou faça restauração destrutiva sobre o banco hospedado. Consulte [pg_dump](https://www.postgresql.org/docs/current/app-pgdump.html) e [pg_restore](https://www.postgresql.org/docs/current/app-pgrestore.html).

```sql
SELECT count(*) FROM django_migrations;
SELECT count(*) FROM core_aluno;
SELECT count(*) FROM core_aula;
SELECT count(*), coalesce(sum(valor), 0) FROM core_mensalidade;
SELECT count(*), coalesce(sum(valor_pago), 0) FROM core_pagamento;
```

## Manutenção, rollback e produção

- Para sincronizar os status após a virada do dia, repita a sessão administrativa temporária substituindo `criar_administrador` por `atualizar_status_mensalidades`. Execute `python manage.py atualizar_status_mensalidades` uma vez e confira o total informado. Após aprovação futura, agende uma execução diária às 00h10 de `America/Sao_Paulo`. O [cron do Render](https://render.com/docs/cronjobs) usa UTC, portanto `10 3 * * *` quando Brasília estiver em UTC−3. Reavalie se o fuso mudar. Use o comando diretamente, sem iniciar o servidor. Não há cron contratado neste Blueprint.
- Antes de cada publicação, salve um backup verificado, a revisão atual e o plano de migrations. Se a nova versão falhar, interrompa novas publicações. Com esquema compatível use [Rollback em Events](https://render.com/docs/rollbacks) se disponível ou publique manualmente a revisão anterior. O rollback do código não desfaz migrations. Confira `/healthz`, login e contagens.
- Com esquema incompatível, suspenda escritas, preserve uma cópia do estado atual e priorize uma correção compatível. Se necessário, restaure o backup prévio em banco isolado, valide, reconcilie alterações posteriores e só então troque a conexão com autorização. Não force migrations nem apague o banco para repetir a implantação. Se não houver destino gratuito disponível, faça o ensaio local e aguarde a decisão de infraestrutura.
- Para produção crie ambiente e banco independentes após aprovação, com chaves novas, limites de acesso, política de retenção, backups automáticos testados, monitoração, capacidade e manutenção programada. Aplique migrations em base limpa. Não promova usuários, sessões ou dados fictícios para a escola real.

## Verificação local

Na raiz com o ambiente virtual já preparado, instale `requirements.txt` e use um PostgreSQL de testes com autorização para criar bancos temporários. Para o desenvolvimento normal, mantenha `AIDEAL_ENV=development`, `python manage.py runserver` em `backend` e `npm run dev` em `frontend`.

```powershell
backend\.venv\Scripts\python -m pip install -r requirements.txt
backend\.venv\Scripts\python backend\manage.py check
Push-Location backend
.venv\Scripts\python manage.py test core
Pop-Location
Push-Location frontend
npm.cmd ci
npm.cmd run build
npx.cmd eslint src/pages/Cursos.jsx src/pages/Professores.jsx
Pop-Location
git diff --check
```

Com Docker, use `docker build -t gm-hml .`. Prepare um arquivo protegido fora do repositório com as variáveis do serviço, uma chave exclusiva e `DATABASE_URL` apontando apenas para PostgreSQL descartável acessível pelo contêiner com TLS. Use `ALLOWED_HOSTS` exato e um proxy local HTTPS confiável. Execute `docker run --rm --env-file CAMINHO_SEGURO -p 127.0.0.1:10000:10000 gm-hml`. O processo inicia com `check --deploy` e aplica migrations. Aponte o proxy para a porta local 10000, valide o roteiro de aceite e repita o início para conferir idempotência. Troque a conexão por um destino inválido em um ensaio separado e confirme que o processo encerra sem publicar a aplicação.
