# Arquitetura do Sistema

## Laboratório de Estudos II — Gestão de Frotas

### 1. Visão geral

O projeto consiste em um protótipo de um módulo de gestão
de manutenção de frotas, desenvolvido para fins acadêmicos,
experimentação tecnológica e aperfeiçoamento profissional.

Seu objetivo é digitalizar o processo de abertura,
acompanhamento, execução e validação de ordens de serviço
(OS), substituindo processos manuais e descentralizados.

O sistema possui arquitetura multiempresa, permitindo
a separação dos dados operacionais de diferentes empresas.

### 2. Tecnologias utilizadas

#### Backend

- Python
- FastAPI
- Uvicorn
- Pydantic
- MongoDB
- Motor
- JWT
- bcrypt
- Pytest

#### Frontend

- React
- JavaScript
- Tailwind CSS
- shadcn/ui
- Axios
- React Router

#### Infraestrutura de desenvolvimento

- Git
- GitHub
- Visual Studio Code
- Ambientes virtuais Python
- Variáveis de ambiente
- MongoDB local com Replica Set para testes transacionais

### 3. Arquitetura geral

O sistema utiliza uma arquitetura cliente-servidor,
com separação entre interface, regras de negócio
e persistência de dados.

Fluxo simplificado:

    Frontend (React)
          |
          | API REST / JSON
          |
    Backend (FastAPI)
          |
          | Motor
          |
    Banco de dados (MongoDB)

O frontend é responsável pela interação com o usuário.

O backend é responsável pela autenticação, autorização,
validação dos dados, regras de negócio e persistência.

As permissões não dependem exclusivamente da interface.

### 4. Organização do backend

    backend/
    ├── core/
    ├── routes/
    ├── services/
    ├── tests/
    ├── .env.example
    ├── models.py
    ├── server.py
    ├── requirements.txt
    ├── requirements-dev.txt
    └── pytest.ini

#### core/

Contém configurações, conexão com o banco de dados,
autenticação e funções compartilhadas.

#### routes/

Organiza os endpoints da API por responsabilidade:

- Autenticação
- Empresas
- Usuários
- Recuperação de senhas
- Veículos
- Ordens de serviço
- Oficina
- Estatísticas

#### services/

Centraliza regras de negócio relacionadas a empresas,
funcionários, usuários e pendências de manutenção.

#### models.py

Contém os modelos de validação utilizados pela API.

#### server.py

Ponto de entrada da aplicação FastAPI, responsável
pela configuração e inicialização dos componentes.

#### tests/

Contém testes automatizados de regras de negócio,
segurança, integração e regressão.

#### Dependências

O arquivo requirements.txt contém as dependências
necessárias para a execução do backend.

O arquivo requirements-dev.txt complementa essas
dependências com ferramentas destinadas aos testes
automatizados.

A instalação foi validada em ambiente virtual limpo.

### 5. Organização do frontend

    frontend/
    ├── public/
    ├── src/
    │   ├── components/
    │   ├── context/
    │   ├── lib/
    │   └── pages/
    └── package.json

O frontend possui interfaces específicas para os
perfis operacionais, componentes reutilizáveis,
gerenciamento de autenticação e comunicação com a API.

### 6. Perfis de acesso

#### Administrador da plataforma (platform_admin)

Responsável pela administração da estrutura multiempresa,
incluindo o cadastro de empresas e supervisores.

Não deve possuir acesso operacional indiscriminado
aos dados das empresas.

A interface administrativa desse perfil ainda
necessita de evolução.

#### Supervisor

Responsável pela gestão operacional da empresa.

Principais responsabilidades:

- Gerenciar funcionários.
- Gerenciar veículos.
- Acompanhar ordens de serviço.
- Encaminhar solicitações para manutenção.
- Validar serviços executados pela oficina.
- Gerenciar solicitações de recuperação de senha.
- Consultar estatísticas operacionais.

#### Motorista

Responsável pela abertura e acompanhamento de suas
próprias solicitações de manutenção.

Seu acesso às ordens de serviço é restrito aos
registros autorizados de sua empresa e autoria.

#### Oficina

Responsável pela execução e registro dos serviços
de manutenção.

Principais responsabilidades:

- Consultar ordens encaminhadas para manutenção.
- Registrar serviços executados.
- Identificar o mecânico executor.
- Registrar pendências de manutenção.
- Encaminhar serviços para validação do supervisor.

### 7. Arquitetura multiempresa

O isolamento dos dados operacionais utiliza o
identificador company_id.

As consultas e operações devem considerar a empresa
vinculada ao usuário autenticado.

O objetivo é impedir que usuários de uma empresa
consultem ou modifiquem registros de outra empresa.

As verificações de isolamento são realizadas no backend.

O isolamento multiempresa possui testes automatizados,
mas permanece sujeito a revisões adicionais de segurança.

### 8. Ordens de serviço

Os estados previstos no sistema são:

- Pendente
- Em Análise
- Em Manutenção
- Aguardando validação
- Concluída
- Rejeitada

Fluxo principal:

    Motorista abre uma solicitação
                |
                v
            Pendente
                |
                v
            Em Análise
                |
                v
          Em Manutenção
                |
                v
       Aguardando validação
                |
                v
            Concluída

O fluxo acima representa o caminho principal,
não todas as transições possíveis.

A conclusão de uma ordem pela oficina não representa
automaticamente sua conclusão definitiva.

A validação final é responsabilidade do supervisor.

### 9. Pendências de manutenção

O sistema permite registrar itens de manutenção
que não foram solucionados durante a execução
de uma ordem de serviço.

Essas pendências podem permanecer vinculadas ao
histórico do veículo e ser encaminhadas para
novas ordens de serviço.

Operações críticas relacionadas às pendências
utilizam transações do MongoDB nos fluxos implementados.

O objetivo é preservar a integridade das informações
e evitar alterações parcialmente executadas.

### 10. Histórico operacional

O sistema mantém registros relacionados à evolução
das ordens de serviço e à execução das manutenções.

Entre as informações registradas estão:

- Alterações de status.
- Datas e horários.
- Responsáveis pelas operações.
- Observações.
- Serviços executados.
- Pendências de manutenção.
- Histórico de manutenção dos veículos.

O histórico operacional não equivale a um sistema
completo e imutável de auditoria de segurança.

### 11. Autenticação e autorização

A autenticação utiliza tokens JWT.

As senhas são armazenadas utilizando hashes bcrypt.

O backend realiza verificações de autenticação,
perfil, vínculo empresarial e permissões aplicáveis
a cada operação.

Tokens destinados à seleção de empresa não podem
ser utilizados como tokens comuns de acesso.

### 12. Recuperação de senha

O fluxo de recuperação de senha dos motoristas
e funcionários da oficina é administrado pelo supervisor.

A senha temporária é gerada no backend utilizando
um gerador criptograficamente seguro.

A senha possui 16 caracteres e não é armazenada
em texto puro no banco de dados.

O usuário deve alterar a senha temporária antes
de acessar as funcionalidades operacionais.

O backend bloqueia operações protegidas enquanto
a alteração obrigatória estiver pendente.

O frontend direciona o usuário para a tela
de alteração de senha.

### 13. Configurações e segurança

As configurações sensíveis são mantidas em
variáveis de ambiente.

Os arquivos .env reais não devem ser publicados
no repositório.

O arquivo .env.example serve como referência
para configuração do ambiente.

Medidas implementadas ou revisadas:

- Hash de senhas.
- Autenticação JWT.
- Controle de acesso por perfil.
- Isolamento de dados por empresa.
- Validação de entradas.
- Proteção de filtros de pesquisa.
- Configuração explícita de origens CORS.
- Alteração obrigatória de senha temporária.
- Transações em operações críticas.
- Separação do banco utilizado pelos testes.
- Exclusão de arquivos sensíveis pelo .gitignore.

### 14. Testes automatizados

O projeto utiliza Pytest para verificar
funcionalidades e regras de negócio.

Os testes abrangem, entre outros pontos:

- Autenticação e autorização.
- Segurança dos tokens JWT.
- Isolamento multiempresa.
- Gestão de veículos.
- Ordens de serviço.
- Permissões de usuários.
- Estatísticas operacionais.
- Recuperação de senha.
- Serviços de oficina.
- Pendências de manutenção.
- Transações e rollback.
- Operações concorrentes.
- Histórico de manutenção.

Na última execução realizada em 09/12/2026,
foram aprovados os 159 testes automatizados.

A validação foi realizada em ambiente virtual limpo,
utilizando exclusivamente as dependências declaradas
nos arquivos de requisitos do projeto.

O comando pip check não identificou incompatibilidades
entre as dependências instaladas.

Os resultados não substituem uma auditoria completa
de segurança ou homologação para produção.

### 15. Limitações e melhorias futuras

O projeto permanece em desenvolvimento experimental
e não possui homologação para utilização em produção.

Entre os pontos previstos para evolução estão:

- Revisão contínua das permissões.
- Revogação de tokens após alterações de senha.
- Recuperação de acesso dos perfis administrativos.
- Revisão da inicialização do administrador.
- Evolução do painel de administração da plataforma.
- Revisão das permissões de consulta da oficina.
- Paginação das consultas.
- Atualização e revisão das dependências.
- Migração futura do Motor para PyMongo Async.
- Ampliação da cobertura de testes.
- Auditoria de segurança mais abrangente.
- Configuração segura de infraestrutura de produção.
- Monitoramento, backups e recuperação de desastres.
- Migração do Create React App e CRACO para o Vite.
- Modernização da interface e da experiência do usuário.
- Tratamento das vulnerabilidades remanescentes
  nas dependências do frontend.
- Documentação detalhada da configuração do Replica Set.

### 16. Considerações finais

O Laboratório de Estudos II — Gestão de Frotas
representa um ambiente de experimentação e
aprendizado aplicado ao desenvolvimento de software.

O projeto busca demonstrar a aplicação prática
de arquitetura cliente-servidor, APIs REST,
bancos de dados, autenticação, autorização,
regras de negócio e testes automatizados.

Este documento deverá ser atualizado conforme
a evolução da arquitetura e das funcionalidades.