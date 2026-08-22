import redis
import time
from config import Config
from filters import should_ignore_url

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
    
    # --- Méthodes existantes ---
    def push_url(self, url, priority='normal'):
        """Ajouter une URL à la file d'attente avec vérification"""
        if not url or url == 'None' or not url.strip():
            return False
        if not url.startswith(('http://', 'https://')):
            return False
        
        # 🆕 Vérifier les filtres avant d'ajouter
        if should_ignore_url(url):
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
        if not self.client:
            return None, 0
        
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
    
    # 🆕 File d'attente différée (pour les erreurs 500)
    def push_retry_delayed(self, url, attempt=1, delay=300):
        """Ajouter une URL à réessayer après un délai (ex: 5 minutes)"""
        if not self.client or not url:
            return False
        
        if not url.startswith(('http://', 'https://')):
            return False
        
        # On stocke l'URL avec le timestamp où elle doit être réessayée
        retry_at = time.time() + delay
        retry_data = f"{url}|||{attempt}|||{retry_at}"
        self.client.zadd('urls:retry_delayed', {retry_data: retry_at})
        print(f"   ⏳ URL mise en attente différée : {url} (réessai dans {delay}s)")
        return True
    
    def pop_retry_delayed(self):
        """Récupérer les URLs à réessayer dont le délai est écoulé"""
        if not self.client:
            return None, 0
        
        now = time.time()
        
        # Récupérer toutes les URLs dont le score <= now
        retry_items = self.client.zrangebyscore('urls:retry_delayed', 0, now)
        
        if not retry_items:
            return None, 0
        
        # Prendre la première (la plus ancienne)
        retry_data = retry_items[0]
        self.client.zrem('urls:retry_delayed', retry_data)
        
        try:
            parts = retry_data.split('|||')
            if len(parts) >= 2:
                url = parts[0].strip()
                attempt = int(parts[1])
                if url and url.startswith(('http://', 'https://')):
                    print(f"   🔁 Réessai différé prêt : {url}")
                    return url, attempt
        except Exception as e:
            print(f"⚠️ Erreur parsing retry différé : {e}")
        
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
            return self.client.llen('urls:to_crawl') + self.client.llen('urls:retry') + self.client.zcard('urls:retry_delayed')
        return 0
    
    def clear_queues(self):
        if self.client:
            self.client.delete('urls:to_crawl')
            self.client.delete('urls:retry')
            self.client.delete('urls:retry_delayed')
            self.client.delete('urls:visited')
            print("🧹 Files Redis vidées")
    
    # --- Gestion des verrous ---
    def acquire_lock(self, url, lock_timeout=60):
        if not self.client or not url:
            return False
        
        lock_key = f"lock:{url}"
        acquired = self.client.set(lock_key, "locked", nx=True, ex=lock_timeout)
        
        if acquired:
            print(f"   🔒 Verrou acquis pour {url}")
        else:
            print(f"   🔒 URL déjà verrouillée")
        
        return acquired
    
    def release_lock(self, url):
        if not self.client or not url:
            return
        
        lock_key = f"lock:{url}"
        self.client.delete(lock_key)
        print(f"   🔓 Verrou libéré pour {url}")
    
    def close(self):
        if self.client:
            self.client.close()
            print("🔒 Connexion Redis fermée")