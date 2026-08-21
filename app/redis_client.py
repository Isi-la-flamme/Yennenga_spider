import redis
from config import Config

class RedisClient:
    def __init__(self):
        self.client = None
    
    def connect(self):
        """Établir la connexion à Redis"""
        try:
            self.client = redis.Redis(
                host=Config.REDIS_HOST,
                port=Config.REDIS_PORT,
                db=Config.REDIS_DB,
                decode_responses=True
            )
            if self.client.ping():
                print("✅ Connexion Redis établie")
                return True
        except Exception as e:
            print(f"❌ Erreur de connexion Redis : {e}")
            return False
    
    def push_url(self, url, priority='normal'):
        """Ajouter une URL à la file d'attente avec priorité"""
        if self.client and url:
            if priority == 'high':
                self.client.lpush('urls:to_crawl', url)  # Priorité haute (LIFO)
            else:
                self.client.rpush('urls:to_crawl', url)  # Priorité normale (FIFO)
            return True
        return False
    
    def pop_url(self):
        """Récupérer une URL de la file d'attente"""
        if self.client:
            return self.client.rpop('urls:to_crawl')
        return None
    
    def push_retry_url(self, url):
        """Ajouter une URL à réessayer plus tard"""
        if self.client and url:
            self.client.rpush('urls:retry', url)
            return True
        return False
    
    def pop_retry_url(self):
        """Récupérer une URL à réessayer"""
        if self.client:
            return self.client.lpop('urls:retry')
        return None
    
    def add_visited(self, url):
        """Marquer une URL comme visitée"""
        if self.client and url:
            self.client.sadd('urls:visited', url)
            return True
        return False
    
    def is_visited(self, url):
        """Vérifier si une URL a déjà été visitée"""
        if self.client and url:
            return self.client.sismember('urls:visited', url)
        return False
    
    def get_pending_count(self):
        """Obtenir le nombre d'URLs en attente"""
        if self.client:
            return self.client.llen('urls:to_crawl') + self.client.llen('urls:retry')
        return 0
    
    def close(self):
        """Fermer la connexion Redis"""
        if self.client:
            self.client.close()
            print("🔒 Connexion Redis fermée")