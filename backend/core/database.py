from motor.motor_asyncio import AsyncIOMotorClient

from core.config import get_mongodb_uri, get_database_name


client = None
db = None


def connect_database():
    global client, db

    client = AsyncIOMotorClient(get_mongodb_uri())
    db = client[get_database_name()]


def close_database():
    global client, db

    if client is not None:
        client.close()

    client = None
    db = None
