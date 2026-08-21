import redis
from config import Config

class RedisClient:
    def __init__(self):
        self.client = None
    
    def connect(self):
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
        if not url or url == 'None' or not url.strip():
            return False
        if not url.startswith(('http://', 'https://')):
            return False
        
        if self.client:
            if priority == 'high':
                self.client.lpush('urls:to_crawl', url)
            else:
                self.client.rpush('urls:to_crawl', url)
            return True
        return False
    
    def pop_url(self):
        if not self.client:
            return None
        
        url = self.client.rpop('urls:to_crawl')
        if url and url != 'None' and url.strip() and url.startswith(('http://', 'https://')):
            return url
        return None
    
    def push_retry_url(self, url, attempt=1):
        if not url or url == 'None' or not url.strip():
            return False
        if not url.startswith(('http://', 'https://')):
            return False
        
        if self.client:
            retry_data = f"{url}|||{attempt}"
            self.client.rpush('urls:retry', retry_data)
            return True
        return False
    
    def pop_retry_url(self):
        """Retourne (url, attempt) ou (None, 0) si vide"""
        if not self.client:
            return None, 0
        
        # Vérifier d'abord si la file retry est vide
        if self.client.llen('urls:retry') == 0:
            return None, 0
        
        retry_data = self.client.lpop('urls:retry')
        if not retry_data:
            return None, 0
        
        try:
            parts = retry_data.split('|||')
            if len(parts) == 2:
                url = parts[0].strip()
                attempt = int(parts[1])
                if url and url != 'None' and url.startswith(('http://', 'https://')):
                    return url, attempt
        except Exception as e:
            print(f"⚠️ Erreur parsing retry : {e}")
        
        return None, 0
    
    def add_visited(self, url):
        if not url or url == 'None' or not url.strip():
            return False
        if self.client:
            self.client.sadd('urls:visited', url)
            return True
        return False
    
    def is_visited(self, url):
        if not url or url == 'None' or not url.strip():
            return True
        if self.client:
            return self.client.sismember('urls:visited', url)
        return False
    
    def get_pending_count(self):
        if self.client:
            return self.client.llen('urls:to_crawl') + self.client.llen('urls:retry')
        return 0
    
    def clear_queues(self):
        if self.client:
            self.client.delete('urls:to_crawl')
            self.client.delete('urls:retry')
            self.client.delete('urls:visited')
            print("🧹 Files Redis vidées")
    
    def close(self):
        if self.client:
            self.client.close()
            print("🔒 Connexion Redis fermée")