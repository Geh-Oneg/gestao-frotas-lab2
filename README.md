# 🚛 Laboratório de Estudos II — Gestão de Frotas

![Python](https://img.shields.io/badge/Python-Backend-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-REST_API-009688)
![React](https://img.shields.io/badge/React-Frontend-61DAFB)
![MongoDB](https://img.shields.io/badge/MongoDB-Database-47A248)
![Status](https://img.shields.io/badge/Status-Em_desenvolvimento-orange)

## 📖 Sobre o projeto

O Laboratório de Estudos II — Gestão de Frotas é um
projeto experimental voltado ao desenvolvimento de
um módulo de gestão de manutenção de veículos.

A proposta é digitalizar o processo de solicitação,
acompanhamento, execução e validação de serviços
de manutenção, centralizando informações e
reduzindo a dependência de processos manuais.

O projeto foi desenvolvido como laboratório de
aprendizado e aplicação prática de conceitos de
desenvolvimento Full Stack, arquitetura de software,
segurança e regras de negócio.

## 🎯 Objetivos

- Digitalizar solicitações de manutenção.
- Centralizar ordens de serviço.
- Facilitar a comunicação entre motoristas,
  supervisores e oficinas.
- Organizar o histórico de manutenção dos veículos.
- Controlar pendências de manutenção.
- Aplicar conceitos de arquitetura multiempresa.
- Desenvolver e validar regras de negócio por
  meio de testes automatizados.

## ⚙️ Principais funcionalidades

- Autenticação de usuários.
- Controle de acesso por perfil.
- Estrutura multiempresa.
- Cadastro e gerenciamento de funcionários.
- Cadastro e gerenciamento de veículos.
- Abertura e acompanhamento de ordens de serviço.
- Registro de serviços executados pela oficina.
- Identificação do mecânico executor.
- Validação de serviços pelo supervisor.
- Gerenciamento de pendências de manutenção.
- Histórico de manutenção dos veículos.
- Dashboard com indicadores operacionais.
- Recuperação de senha.
- Alteração obrigatória de senha temporária.

## 👥 Perfis de acesso

| Perfil | Responsabilidade |
|---|---|
| Administrador da plataforma | Administração da estrutura multiempresa |
| Supervisor | Gestão operacional e validação dos serviços |
| Motorista | Abertura e acompanhamento de solicitações |
| Oficina | Execução e registro de manutenções |

## 🔄 Fluxo operacional

1. O motorista registra uma solicitação de manutenção.
2. O supervisor analisa a solicitação.
3. A ordem de serviço é encaminhada para manutenção.
4. A oficina registra os serviços executados.
5. Eventuais pendências são registradas.
6. O supervisor realiza a validação final.
7. As informações permanecem no histórico operacional.

## 🛠️ Tecnologias utilizadas

### Backend

- Python
- FastAPI
- Pydantic
- Uvicorn
- MongoDB
- Motor
- JWT
- bcrypt
- Pytest

### Frontend

- React
- JavaScript
- Tailwind CSS
- shadcn/ui
- Axios
- React Router

### Ferramentas de desenvolvimento

- Visual Studio Code
- Git
- GitHub
- MongoDB
- Ambientes virtuais Python

## 🏗️ Arquitetura

O projeto utiliza uma arquitetura cliente-servidor,
com comunicação entre frontend e backend por meio
de uma API REST.

    React → FastAPI → MongoDB

As regras de negócio, validações e permissões
são processadas no backend.

A documentação técnica detalhada está disponível em:

[ARCHITECTURE.md](./ARCHITECTURE.md)

## 🔐 Segurança

O projeto aplica conceitos e práticas de segurança,
incluindo:

- Armazenamento de senhas com hash bcrypt.
- Autenticação por tokens JWT.
- Controle de acesso baseado em perfis.
- Isolamento de dados entre empresas.
- Validação de entradas.
- Geração segura de senhas temporárias.
- Alteração obrigatória de senha temporária.
- Configuração por variáveis de ambiente.
- Transações em operações críticas.
- Testes automatizados de permissões e segurança.

Essas medidas não substituem uma auditoria
completa de segurança ou homologação para produção.

## 🧪 Testes automatizados

O backend possui testes automatizados desenvolvidos
com Pytest, abrangendo:

- Autenticação.
- Autorização.
- Isolamento multiempresa.
- Regras de negócio.
- Ordens de serviço.
- Recuperação de senha.
- Pendências de manutenção.
- Transações e rollback.
- Operações concorrentes.
- Testes de regressão.

### Último resultado registrado — 09/12/2026

- 159 testes aprovados.
- 100% dos testes executados com sucesso.
- Validação realizada em ambiente virtual limpo.
- Nenhuma incompatibilidade detectada pelo `pip check`.

## 🚀 Execução local

### Pré-requisitos

O projeto foi desenvolvido e validado no Windows,
utilizando as seguintes versões:

- Python 3.11.9
- Node.js 26.13.1
- npm 11.20.0
- MongoDB Server 9.0.4
- Git

O MongoDB deve estar configurado com um Replica Set
ativo, necessário para as operações transacionais
utilizadas pelo sistema.

O ambiente local de referência utiliza o Replica Set
`rs0`, na porta `27017`.

As versões informadas correspondem ao ambiente
validado, não necessariamente às versões mínimas
suportadas.

### Configuração do backend

A partir da raiz do projeto, execute os comandos abaixo
no PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Crie o arquivo `.env` a partir do modelo disponibilizado:

```powershell
Copy-Item .env.example .env
```

Configure as variáveis de ambiente no arquivo `.env`:

| Variável | Finalidade |
|---|---|
| MONGODB_URI | Conexão com o MongoDB e Replica Set |
| DB_NAME | Nome do banco de dados |
| CORS_ORIGINS | Origens autorizadas |
| JWT_SECRET | Chave secreta de autenticação |
| ADMIN_MATRICULA | Matrícula do administrador inicial |
| ADMIN_PASSWORD | Senha do administrador inicial |
| ADMIN_NAME | Nome do administrador inicial |

Substitua os valores de exemplo por credenciais próprias
e seguras. Nunca compartilhe ou versione o arquivo `.env`.

Com o MongoDB em execução, inicie o backend:

```powershell
uvicorn server:app --reload
```

Endereços locais:

- API: http://localhost:8000
- Documentação Swagger: http://localhost:8000/docs
- Documentação ReDoc: http://localhost:8000/redoc

O modo `--reload` destina-se exclusivamente ao
desenvolvimento local.

### Configuração do frontend

Abra um novo terminal PowerShell na raiz do projeto
e execute:

```powershell
cd frontend
npm ci
```

Crie o arquivo de configuração de ambiente:

```powershell
Copy-Item .env.example .env
```

O arquivo `.env` deverá conter o endereço do backend:

```env
REACT_APP_BACKEND_URL=http://localhost:8000
```

Com o backend em execução, inicie o frontend:

```powershell
npm start
```

A aplicação estará disponível em:

http://localhost:3000

Para gerar uma versão compilada do frontend:

```powershell
npm run build
```

Os arquivos compilados serão gerados na pasta `build/`.

O projeto utiliza npm como gerenciador de dependências,
com as versões registradas no arquivo `package-lock.json`.

### Execução dos testes automatizados

Abra um terminal PowerShell na raiz do projeto:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

Configure um banco exclusivo para os testes:

```powershell
$env:DB_NAME = "gestao_frotas_test"
$env:MONGODB_URI = "mongodb://localhost:27017/?replicaSet=rs0"
```

Execute a suíte de testes:

```powershell
python -m pytest tests -n 0 -v
```

Resultado da última validação em 09/12/2026:

- 159 testes aprovados.
- Dependências validadas em ambiente virtual limpo.
- Nenhuma incompatibilidade detectada pelo `pip check`.

**Atenção:** nunca execute os testes utilizando um banco
de produção ou que contenha dados reais.

Os testes automatizados validam os cenários implementados,
mas não garantem a ausência de falhas ou vulnerabilidades.

## 📸 Demonstração e capturas de tela
As capturas de tela abaixo apresentam a versão atual
do sistema, utilizando exclusivamente dados fictícios
para fins de demonstração.

### Tela de login

![Tela de login](docs/screenshots/login.jpeg)

### Painel do supervisor

![Painel do supervisor](docs/screenshots/dashboard-supervisor.jpeg)

### Painel do motorista

![Painel do motorista](docs/screenshots/dashboard-motorista.jpeg)

### Abertura de ordem de serviço

![Nova ordem de serviço](docs/screenshots/nova-os.jpeg)

### Painel da oficina

![Painel da oficina](docs/screenshots/dashboard-oficina.jpeg)

### Detalhes e histórico da ordem de serviço

![Detalhes da OS](docs/screenshots/detalhes-os.jpeg)


## ⚠️ Limitações conhecidas e melhorias futuras

O sistema encontra-se em desenvolvimento experimental
e ainda não está preparado para utilização em produção.

### Dependências do frontend

Durante a revisão técnica, foram realizadas atualizações,
remoções de dependências desnecessárias e correções
de incompatibilidades.

A auditoria com `npm audit` apresentou os seguintes resultados:

| Classificação | Antes | Depois |
|---|---:|---:|
| Baixa | 6 | 4 |
| Moderada | 34 | 39 |
| Alta | 26 | 13 |
| Crítica | 4 | 1 |
| **Total** | **70** | **57** |

Parte das vulnerabilidades remanescentes está associada
à cadeia de dependências do Create React App (CRA).

Atualizações forçadas que poderiam comprometer o
funcionamento da aplicação não foram realizadas.

### Melhorias planejadas

- Migração do Create React App e CRACO para o Vite.
- Modernização da interface e da experiência do usuário.
- Migração do driver Motor para a API assíncrona do PyMongo.
- Aprimoramento da gestão e revogação de sessões JWT.
- Revisão do provisionamento de administradores.
- Revisão das permissões operacionais.
- Aprimoramento da paginação e das consultas.
- Ampliação da cobertura de testes.
- Auditoria de segurança antes de uma eventual publicação
  em ambiente de produção.

As limitações são registradas como parte do processo
de aprendizado e evolução técnica do projeto.

## 📋 Status do projeto

Em desenvolvimento experimental.

O sistema possui funcionalidades operacionais
implementadas, mas ainda necessita de revisões,
melhorias e validações antes de uma eventual
utilização em ambiente de produção.

## 📚 Aprendizados

Este projeto representa a aplicação prática
de conhecimentos relacionados a:

- Desenvolvimento Full Stack.
- Desenvolvimento de APIs REST.
- Modelagem de dados.
- Arquitetura multiempresa.
- Autenticação e autorização.
- Segurança de aplicações.
- Testes automatizados.
- Integridade de dados.
- Controle de versionamento.
- Documentação técnica.
- Desenvolvimento assistido por inteligência artificial.

## 👨‍💻 Autor

**Genilson de Onegreiros**

Projeto de estudo e desenvolvimento profissional,
com foco em tecnologia, desenvolvimento de software
e transição de carreira.

[GitHub](https://github.com/Geh-Oneg)

---

Laboratório de Estudos II — Gestão de Frotas