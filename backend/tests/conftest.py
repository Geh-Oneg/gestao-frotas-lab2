import os

# Configuração exclusiva do processo de testes.
os.environ["DB_NAME"] = "gestao_frotas_test"

os.environ["JWT_SECRET"] = "chave-ficticia-exclusiva-para-testes-automatizados-labII"

os.environ["ADMIN_MATRICULA"] = "ADMIN_TESTE"
os.environ["ADMIN_PASSWORD"] = "SenhaExclusivaTeste123"
os.environ["ADMIN_NAME"] = "Administrador Teste"

os.environ["CORS_ORIGINS"] = "http://localhost:3000"