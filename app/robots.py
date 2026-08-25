import requests
import time
from urllib.parse import urlparse, urljoin
from logger import logger

class RobotsParser:
    """Parser de robots.txt avec cache TTL et gestion du Crawl-Delay."""

    CACHE_TTL = 3600  # 1 heure
    DEFAULT_CRAWL_DELAY = 2  # secondes

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'YennengaSpider/1.0'
        })
        self.cache = {}  # {domain: {'text': str, 'rules': dict, 'timestamp': float}}

    def get_robots(self, base_url):
        """Récupérer le robots.txt d'un site (avec cache)."""
        parsed = urlparse(base_url)
        domain = parsed.netloc.lower()

        # Vérifier le cache
        cached = self.cache.get(domain)
        if cached:
            age = time.time() - cached['timestamp']
            if age < self.CACHE_TTL:
                logger.debug(f"📄 robots.txt en cache pour {domain} (âge: {int(age)}s)")
                return cached['text']

        robots_url = f"{parsed.scheme}://{domain}/robots.txt"

        try:
            response = self.session.get(robots_url, timeout=10)
            if response.status_code == 200:
                text = response.text
                self.cache[domain] = {
                    'text': text,
                    'rules': self._parse_rules(text),
                    'timestamp': time.time()
                }
                logger.debug(f"📄 robots.txt chargé pour {domain}")
                return text
        except requests.exceptions.Timeout:
            logger.warning(f"   ⏰ Timeout robots.txt pour {domain}")
        except Exception as e:
            logger.debug(f"   ⚠️ robots.txt indisponible pour {domain} : {e}")

        # Pas de robots.txt = tout est autorisé
        self.cache[domain] = {'text': None, 'rules': {}, 'timestamp': time.time()}
        return None

    def _parse_rules(self, robots_text):
        """Parser les règles Disallow/Allow/Crawl-delay."""
        if not robots_text:
            return {}

        lines = robots_text.split('\n')
        current_agent = None
        rules = {
            'disallow': [],
            'allow': [],
            'crawl_delay': self.DEFAULT_CRAWL_DELAY,
        }

        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue

            if line.lower().startswith('user-agent'):
                parts = line.split(':', 1)
                if len(parts) == 2:
                    agent = parts[1].strip().lower()
                    current_agent = agent
                    # On parse pour notre user-agent ou wildcard
                    if agent == '*' or 'yennenga' in agent:
                        rules['disallow'] = []
                        rules['allow'] = []

            elif current_agent and (current_agent == '*' or 'yennenga' in current_agent):
                if line.lower().startswith('disallow'):
                    parts = line.split(':', 1)
                    if len(parts) == 2:
                        path = parts[1].strip()
                        if path:
                            rules['disallow'].append(path)

                elif line.lower().startswith('allow'):
                    parts = line.split(':', 1)
                    if len(parts) == 2:
                        path = parts[1].strip()
                        if path:
                            rules['allow'].append(path)

                elif line.lower().startswith('crawl-delay'):
                    parts = line.split(':', 1)
                    if len(parts) == 2:
                        try:
                            delay = float(parts[1].strip())
                            rules['crawl_delay'] = delay
                        except ValueError:
                            pass

        return rules

    def is_allowed(self, url, user_agent='YennengaSpider'):
        """Vérifier si une URL est autorisée par le robots.txt."""
        parsed = urlparse(url)
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        path = parsed.path or '/'

        robots_text = self.get_robots(base_url)
        if not robots_text:
            return True  # Pas de robots.txt, on autorise

        domain = parsed.netloc.lower()
        cached = self.cache.get(domain, {})
        rules = cached.get('rules', {})

        # D'abord les règles Allow (priorité)
        for rule in rules.get('allow', []):
            if path.startswith(rule):
                return True

        # Ensuite les règles Disallow
        for rule in rules.get('disallow', []):
            if path.startswith(rule):
                return False

        return True

    def get_crawl_delay(self, url):
        """Récupérer le Crawl-Delay spécifique au domaine."""
        parsed = urlparse(url)
        domain = parsed.netloc.lower()

        # S'assurer que le robots.txt est chargé
        self.get_robots(f"{parsed.scheme}://{domain}")

        cached = self.cache.get(domain, {})
        rules = cached.get('rules', {})

        return rules.get('crawl_delay', self.DEFAULT_CRAWL_DELAY)