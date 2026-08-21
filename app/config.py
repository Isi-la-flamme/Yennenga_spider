import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Postgres
    POSTGRES_HOST = os.getenv('POSTGRES_HOST', 'postgres')
    POSTGRES_PORT = int(os.getenv('POSTGRES_PORT', 5432))
    POSTGRES_USER = os.getenv('POSTGRES_USER', 'crawler')
    POSTGRES_PASSWORD = os.getenv('POSTGRES_PASSWORD', 'supersecret')
    POSTGRES_DB = os.getenv('POSTGRES_DB', 'yennenga')
    
    # Redis
    REDIS_HOST = os.getenv('REDIS_HOST', 'redis')
    REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
    REDIS_DB = int(os.getenv('REDIS_DB', 0))
    
    # Crawler
    CRAWL_DELAY = int(os.getenv('CRAWL_DELAY', 2))
    MAX_RETRIES = int(os.getenv('MAX_RETRIES', 3))
    USER_AGENT = os.getenv('USER_AGENT', 'Mozilla/5.0 (Yennenga Spider/1.0)')
    TIMEOUT = int(os.getenv('TIMEOUT', 10))