import requests
from urllib.parse import urlparse, urljoin
from logger import logger

class RobotsParser:
    """Parser de robots.txt"""
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Yennenga-Spider/1.0'
        })
        self.cache = {}
    
    def get_robots(self, base_url):
        """Récupérer le robots.txt d'un site"""
        parsed = urlparse(base_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        
        if robots_url in self.cache:
            return self.cache[robots_url]
        
        try:
            response = self.session.get(robots_url, timeout=10)
            if response.status_code == 200:
                self.cache[robots_url] = response.text
                logger.debug(f"📄 robots.txt chargé pour {parsed.netloc}")
                return response.text
        except:
            pass
        
        self.cache[robots_url] = None
        return None
    
    def is_allowed(self, url, user_agent='Yennenga-Spider'):
        """Vérifier si une URL est autorisée par le robots.txt"""
        parsed = urlparse(url)
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        
        robots_text = self.get_robots(base_url)
        if not robots_text:
            return True  # Pas de robots.txt, on autorise
        
        # Parsing simple du robots.txt
        lines = robots_text.split('\n')
        current_user_agent = None
        disallow_rules = []
        allow_rules = []
        
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            
            if line.lower().startswith('user-agent'):
                parts = line.split(':', 1)
                if len(parts) == 2:
                    agent = parts[1].strip().lower()
                    current_user_agent = agent
                    if agent == '*' or agent == user_agent.lower():
                        # Commencer une nouvelle section
                        disallow_rules = []
                        allow_rules = []
            
            elif current_user_agent and (current_user_agent == '*' or current_user_agent == user_agent.lower()):
                if line.lower().startswith('disallow'):
                    parts = line.split(':', 1)
                    if len(parts) == 2:
                        path = parts[1].strip()
                        if path:
                            disallow_rules.append(path)
                elif line.lower().startswith('allow'):
                    parts = line.split(':', 1)
                    if len(parts) == 2:
                        path = parts[1].strip()
                        if path:
                            allow_rules.append(path)
        
        # Vérifier les règles
        path = parsed.path or '/'
        
        # D'abord les règles Allow (priorité)
        for rule in allow_rules:
            if path.startswith(rule):
                return True
        
        # Ensuite les règles Disallow
        for rule in disallow_rules:
            if path.startswith(rule):
                return False
        
        return True