import os

def get_mongodb_uri() -> str:
    return os.environ["MONGODB_URI"]

def get_database_name() -> str:
    return os.environ["DB_NAME"]

def get_jwt_secret() -> str:
    return os.environ["JWT_SECRET"]
