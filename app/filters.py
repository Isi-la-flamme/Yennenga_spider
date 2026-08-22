"""
Filtres et blocages pour Yennenga Spider
Toute la logique de filtrage est centralisée ici
"""

from urllib.parse import urlparse

# ============================================================
# 1. FILTRES GLOBAUX (applicables à tous les domaines)
# ============================================================

# Extensions de fichiers à ignorer
BLOCKED_EXTENSIONS = [
    '.jpg', '.jpeg', '.png', '.gif', '.svg', '.ico', '.webp',
    '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
    '.zip', '.rar', '.tar', '.gz', '.7z',
    '.mp3', '.mp4', '.avi', '.mkv', '.mov',
    '.exe', '.msi', '.dmg', '.apk',
]

# Mots-clés à ignorer (pages sans intérêt)
BLOCKED_KEYWORDS = [
    'login', 'log-in', 'signin', 'sign-in',
    'admin', 'administrator', 'dashboard',
    'logout', 'log-out',
    'register', 'signup', 'sign-up',
    'cart', 'panier', 'checkout', 'commande',
    'search', 'recherche', 's=', 'q=',
    'utm_', 'fbclid', 'ref=',
]
ALLOWED_KEYWORDS = [
    'actualite', 'news', 'article', 'evenement', 'event',
]

# Longueur minimale du contenu pour être sauvegardé (global)
MIN_CONTENT_LENGTH = 200

# Longueur maximale d'une URL
MAX_URL_LENGTH = 500


# ============================================================
# 2. FILTRES PAR DOMAINE
# ============================================================

DOMAIN_FILTERS = {
    'lefaso.net': {
        'patterns_to_ignore': ['breve', 'short', 'flash', 'alerte'],
        'min_content_length': 200,
        'max_pages': 2000,
    },
    'sidwaya.bf': {
        'patterns_to_ignore': ['breve', 'flash'],
        'min_content_length': 300,
        'max_pages': 1500,
    },
    'assembleenationale.bf': {
        'patterns_to_ignore': ['Questionorales'],
        'min_content_length': 100,
        'max_pages': 1000,
    },
    'primature.gov.bf': {
        'patterns_to_ignore': ['author', 'token'],
        'min_content_length': 150,
        'max_pages': 2000,
    },
    'gouvernement.gov.bf': {
        'patterns_to_ignore': ['cat=', 'author'],
        'min_content_length': 150,
        'max_pages': 3000,
    },
}

DEFAULT_CONFIG = {
    'min_content_length': MIN_CONTENT_LENGTH,
    'max_pages': 1000,
    'patterns_to_ignore': [],
}


# ============================================================
# 3. FONCTIONS UTILITAIRES
# ============================================================

def get_domain(url):
    """Extraire le domaine d'une URL (sans www.)"""
    if not url:
        return None
    parsed = urlparse(url)
    domain = parsed.netloc.lower()
    if domain.startswith('www.'):
        domain = domain[4:]
    return domain


def get_domain_config(domain):
    """Récupérer la configuration pour un domaine donné"""
    if not domain:
        return DEFAULT_CONFIG
    if domain.startswith('www.'):
        domain = domain[4:]
    return DOMAIN_FILTERS.get(domain, DEFAULT_CONFIG)


def get_min_content_length(url):
    """Récupérer la longueur minimale de contenu pour une URL"""
    domain = get_domain(url)
    config = get_domain_config(domain)
    return config.get('min_content_length', MIN_CONTENT_LENGTH)


def get_max_pages(url):
    """Récupérer le nombre maximum de pages pour une URL"""
    domain = get_domain(url)
    config = get_domain_config(domain)
    return config.get('max_pages', DEFAULT_CONFIG['max_pages'])


def should_ignore_url(url):
    """
    Vérifier si une URL doit être ignorée
    Retourne True si l'URL doit être ignorée, False sinon
    """
    if not url:
        return True
    
    url_lower = url.lower()
    domain = get_domain(url)
    
    # 1. Vérifier les extensions bloquées
    for ext in BLOCKED_EXTENSIONS:
        if url_lower.endswith(ext):
            return True
    
    # 2. Vérifier les mots-clés globaux
    for pattern in BLOCKED_KEYWORDS:
        if pattern in url_lower:
            return True
    
    # 3. Vérifier les patterns spécifiques au domaine
    if domain:
        config = get_domain_config(domain)
        for pattern in config.get('patterns_to_ignore', []):
            if pattern in url_lower:
                return True
    
    # 4. Vérifier la longueur de l'URL
    if len(url) > MAX_URL_LENGTH:
        return True
    
    return False


def should_save_page(content, title, url):
    """
    Vérifier si le contenu est assez riche pour être sauvegardé
    """
    if not content and not title:
        return False
    
    clean_content = content.strip() if content else ""
    clean_title = title.strip() if title else ""
    
    # Longueur minimale spécifique au domaine
    min_length = get_min_content_length(url)
    
    # Ignorer les pages avec trop peu de contenu
    if len(clean_content) < min_length:
        return False
    
    # Ignorer les pages qui sont juste des titres ou des menus
    if len(clean_content) < 100 and len(clean_title) < 20:
        return False
    
    return True