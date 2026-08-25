import redis
import time
from config import Config
from filters import should_ignore_url

class RedisClient:
    """Client Redis avec 3 files prioritaires : high, normal, low.

    BRPOP scanne dans l'ordre [high, normal, low] et retourne
    le premier élément trouvé (FIFO par queue).
    """

    QUEUES = {
        'high': 'urls:high',
        'normal': 'urls:normal',
        'low': 'urls:low',
    }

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

    # --- Files prioritaires ---
    def push_url(self, url, priority='normal'):
        """Ajouter une URL à la file d'attente avec vérification.

        priority: 'high' | 'normal' | 'low'
        Toutes les queues utilisent LPUSH (gauche) pour être
        consommées en FIFO par BRPOP (droite).
        """
        if not url or url == 'None' or not url.strip():
            return False
        if not url.startswith(('http://', 'https://')):
            return False

        # Vérifier les filtres avant d'ajouter
        if should_ignore_url(url):
            return False

        if self.client:
            queue = self.QUEUES.get(priority, self.QUEUES['normal'])
            self.client.lpush(queue, url)
            return True
        return False

    def pop_url(self, timeout=5):
        """Récupérer une URL depuis les files prioritaires.

        BRPOP scanne dans l'ordre : high → normal → low.
        Retourne l'URL la plus ancienne de la première queue non vide.
        """
        if not self.client:
            return None

        # Ordre de priorité : high d'abord, puis normal, puis low
        result = self.client.brpop(
            [self.QUEUES['high'], self.QUEUES['normal'], self.QUEUES['low']],
            timeout=timeout
        )

        if result:
            # brpop retourne (queue_name, element)
            _, url = result
            if url and url != 'None' and url.strip() and url.startswith(('http://', 'https://')):
                return url

        return None

    # --- File retry classique ---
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

    # --- File différée (pour les erreurs 500) ---
    def push_retry_delayed(self, url, attempt=1, delay=300):
        """Ajouter une URL à réessayer après un délai (ex: 5 minutes)"""
        if not self.client or not url:
            return False

        if not url.startswith(('http://', 'https://')):
            return False

        retry_at = time.time() + delay
        retry_data = f"{url}|||{attempt}|||{retry_at}"
        self.client.zadd('urls:retry_delayed', {retry_data: retry_at})
        print(f"   ⏳ URL mise en attente différée : {url} (réessai dans {delay}s)")
        return True

    def pop_retry_delayed(self):
        """Récupérer atomiquement une URL à réessayer dont le délai est écoulé.

        Utilise ZPOPMIN (Redis 5.0+) pour récupérer ET supprimer
        l'élément en une seule opération atomique.
        """
        if not self.client:
            return None, 0

        now = time.time()

        # ZPOPMIN est atomique : récupère + supprime en une opération
        result = self.client.zpopmin('urls:retry_delayed', count=1)

        if not result:
            return None, 0

        retry_data, score = result[0]

        # Si le score est dans le futur, c'est trop tôt — on remet
        if score > now:
            self.client.zadd('urls:retry_delayed', {retry_data: score})
            return None, 0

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

    # --- URLs visitées ---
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
        """Nombre total d'URLs en attente (toutes queues confondues)."""
        if self.client:
            return (
                self.client.llen(self.QUEUES['high']) +
                self.client.llen(self.QUEUES['normal']) +
                self.client.llen(self.QUEUES['low']) +
                self.client.llen('urls:retry') +
                self.client.zcard('urls:retry_delayed')
            )
        return 0

    def clear_queues(self):
        """Vider toutes les files d'attente."""
        if self.client:
            self.client.delete(self.QUEUES['high'])
            self.client.delete(self.QUEUES['normal'])
            self.client.delete(self.QUEUES['low'])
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

    def renew_lock(self, url, timeout=60):
        """Prolonger un verrou existant (heartbeat pendant traitement long).

        Ne crée PAS de nouveau verrou — échoue silencieusement si le lock
        a déjà expiré (le worker est probablement mort).
        """
        if not self.client or not url:
            return False

        lock_key = f"lock:{url}"
        # PEXPIRE ne modifie que si la clé existe
        renewed = self.client.pexpire(lock_key, timeout * 1000)
        if renewed:
            print(f"   💓 Heartbeat lock {url} (+{timeout}s)")
        return renewed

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