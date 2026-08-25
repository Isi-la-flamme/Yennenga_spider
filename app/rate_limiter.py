import time
from urllib.parse import urlparse
from logger import logger

class RateLimiter:
    """Rate limiter distribué basé sur Redis.

    Garantit qu'un domaine n'est pas crawlé plus souvent que
    son crawl_delay (global ou spécifié par robots.txt).

    Architecture Redis :
        rate_limit:<domain> → timestamp (float) du dernier crawl
    """

    def __init__(self, redis_client):
        self.redis = redis_client
        self.key_prefix = "rate_limit:"

    def _get_key(self, domain):
        """Générer la clé Redis pour un domaine."""
        return f"{self.key_prefix}{domain}"

    def wait_if_needed(self, url, crawl_delay=2):
        """Attendre si nécessaire avant de crawler l'URL.

        Retourne le nombre de secondes attendues (0 si pas d'attente).
        """
        if not self.redis.client:
            return 0

        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith('www.'):
            domain = domain[4:]

        key = self._get_key(domain)

        # Récupérer le dernier crawl
        last_crawl_str = self.redis.client.get(key)

        if last_crawl_str:
            last_crawl = float(last_crawl_str)
            elapsed = time.time() - last_crawl
            remaining = crawl_delay - elapsed

            if remaining > 0:
                logger.info(f"   ⏳ Rate limit {domain} : attente {remaining:.1f}s (delay={crawl_delay}s)")
                time.sleep(remaining)
                return remaining

        return 0

    def mark_crawled(self, url):
        """Marquer un domaine comme crawlé maintenant."""
        if not self.redis.client:
            return

        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith('www.'):
            domain = domain[4:]

        key = self._get_key(domain)
        self.redis.client.set(key, str(time.time()))

    def get_last_crawl(self, url):
        """Récupérer le timestamp du dernier crawl d'un domaine."""
        if not self.redis.client:
            return None

        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith('www.'):
            domain = domain[4:]

        key = self._get_key(domain)
        val = self.redis.client.get(key)
        return float(val) if val else None