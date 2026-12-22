# Sistema de Gestão para Escola de Música

Sistema web desenvolvido para auxiliar na gestão de uma escola de música, a partir de necessidades reais identificadas durante o levantamento de requisitos.

A aplicação centraliza informações de alunos e mensalidades e oferece recursos para organização e acompanhamento da rotina administrativa da escola.

## Identidade por instalação

Edite [frontend/src/identidade.js](frontend/src/identidade.js) para definir nome, título da aba, logotipo, cor principal e fundo da navegação. Coloque o arquivo de imagem em `frontend/public` e informe o caminho a partir da raiz, por exemplo `/marca.svg`. A marca é usada no login, menu e favicon. Escolha cores com contraste para texto branco. Refaça o build do frontend após alterar a identidade. Os grupos e identificadores técnicos permanecem iguais.

## Painéis

A gestão acessa `/dashboard`. Alunos ativos, aulas ainda agendadas para hoje e experimentais ativos com aula realizada no curso atual refletem a situação atual. O seletor financeiro usa a competência da cobrança. O saldo em aberto inclui atrasos. O painel do professor em `/inicio` usa somente a agenda autorizada. As pendências contam fichas de frequência de aulas iniciadas e não canceladas. Os painéis consultam os dados ao abrir, ao recuperar o foco e a cada minuto enquanto visíveis.

## Segurança e primeiro acesso

Consulte [as instruções de instalação, perfis e implantação](SEGURANCA.md) antes de iniciar o sistema.

Consulte [o contrato financeiro e o roteiro de migração](FINANCEIRO.md) para pagamentos, auditoria, efetivação e geração mensal.

Consulte [o fluxo acadêmico e os cuidados com o histórico](ACADEMICO.md) antes de aplicar a migration 0011.

## 🛠️ Tecnologias

- Python
- Django
- Django REST Framework
- React
- JavaScript
- PostgreSQL
- Git/GitHub

## ✨ Funcionalidades

- Cadastro, edição e exclusão de alunos
- Gerenciamento de mensalidades
- Controle de status e vencimentos
- Gestão de informações administrativas
- Comunicação entre frontend e API REST

## 🏗️ Arquitetura

O projeto utiliza uma arquitetura separando frontend e backend:

- **Frontend:** React
- **Backend:** Django + Django REST Framework
- **Banco de dados:** PostgreSQL

## 🌐 Aplicação

[Acessar sistema](https://gestao-escola-musica.vercel.app/)
