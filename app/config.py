import os
import warnings
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Configuration générale de Yennenga Spider"""

    # Version
    VERSION = "0.3.0"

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
    REQUEST_TIMEOUT = int(os.getenv('REQUEST_TIMEOUT', 30))
    MAX_PAGES_PER_SITE = int(os.getenv('MAX_PAGES_PER_SITE', 1000))

    # 🆕 SSL : True par défaut (sécurisé). Désactiver uniquement via env explicite.
    VERIFY_SSL = os.getenv('VERIFY_SSL', 'true').lower() == 'true'
    if not VERIFY_SSL:
        warnings.warn(
            "⚠️  VERIFY_SSL=False — Les certificats SSL ne sont pas vérifiés. "
            "Ceci est dangereux en production et ne doit être utilisé qu'en développement.",
            RuntimeWarning
        )

    # 🆕 User-Agent propre (pas Chrome — on s'identifie clairement)
    USER_AGENT = os.getenv(
        'USER_AGENT',
        f'YennengaSpider/{VERSION} (+https://github.com/yennenga-spider; contact@yennenga.bf)'
    )

    # 🆕 Limites de sécurité
    MAX_RESPONSE_SIZE = int(os.getenv('MAX_RESPONSE_SIZE', 10 * 1024 * 1024))  # 10 MB

    # Timeouts
    CONNECT_TIMEOUT = int(os.getenv('CONNECT_TIMEOUT', 5))
    READ_TIMEOUT = int(os.getenv('READ_TIMEOUT', 15))
    RETRY_DELAY = int(os.getenv('RETRY_DELAY', 60))
    RETRY_BACKOFF = int(os.getenv('RETRY_BACKOFF', 2))
    MAX_RETRY_DELAY = int(os.getenv('MAX_RETRY_DELAY', 3600))