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
    REQUEST_TIMEOUT = int(os.getenv('REQUEST_TIMEOUT', 30))
    MAX_PAGES_PER_SITE = int(os.getenv('MAX_PAGES_PER_SITE', 1000))
    USER_AGENT = os.getenv('USER_AGENT', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
    VERIFY_SSL = os.getenv('VERIFY_SSL', 'False').lower() == 'true'


       # Gestion des réessais
    MAX_RETRIES = int(os.getenv('MAX_RETRIES', 3))  # Nombre max de tentatives
    RETRY_DELAY = int(os.getenv('RETRY_DELAY', 60))  # Délai en secondes entre les tentatives
    RETRY_BACKOFF = int(os.getenv('RETRY_BACKOFF', 2))  # Facteur d'augmentation (exponentiel)
    MAX_RETRY_DELAY = int(os.getenv('MAX_RETRY_DELAY', 3600))  # Délai max (1 heure)

     # Filtres
    ALLOWED_EXTENSIONS = ['html', 'htm', 'php', 'asp', 'aspx', 'jsp', 'do', 'action']
    BLOCKED_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.gif', '.svg', '.ico', '.webp',
                          '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
                          '.zip', '.rar', '.tar', '.gz', '.7z',
                          '.mp3', '.mp4', '.avi', '.mkv', '.mov',
                          '.exe', '.msi', '.dmg', '.apk']
    
    BLOCKED_KEYWORDS = ['login', 'log-in', 'signin', 'sign-in', 
                        'admin', 'administrator', 'dashboard',
                        'logout', 'log-out', 'signout', 'sign-out',
                        'register', 'signup', 'sign-up',
                        'cart', 'panier', 'checkout', 'commande',
                        'search', 'recherche', 'q=', 's=']
    
    ALLOWED_KEYWORDS = ['actualite', 'actualités', 'news', 'article', 
                        'communique', 'communiqué', 'presse',
                        'ministere', 'ministère', 'gouvernement',
                        'service', 'annuaire', 'contact']
    
    MAX_URL_LENGTH = 500  # Ignorer les URLs trop longues
    MIN_CONTENT_LENGTH = 50  # Ignorer les pages avec peu de contenu