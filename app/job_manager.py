import json
import hashlib
import time
from datetime import datetime
from urllib.parse import urlparse
from logger import logger

class JobState:
    """États possibles d'un job de crawl."""
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    RETRY = "RETRY"
    DEAD = "DEAD"


class JobManager:
    """Gestionnaire du cycle de vie des jobs de crawl.

    Architecture Redis :
        jobs:all       → Hash {job_id: json(job_data)}
        jobs:processing → Set {job_id} (jobs en cours)
        jobs:dead      → List [job_id, ...] (DLQ)

    Cycle de vie :
        QUEUED → PROCESSING → SUCCESS
                          → FAILED → RETRY → PROCESSING
                                           → DEAD (max retries)
    """

    def __init__(self, redis_client):
        self.redis = redis_client
        self.max_processing_time = 120  # secondes avant considération orphelin
        self.max_retries = 3

    # --- Génération d'ID ---
    def get_job_id(self, url):
        """Générer un ID unique et déterministe pour une URL."""
        # Normaliser l'URL pour la déduplication
        normalized = self._normalize_for_hash(url)
        return hashlib.sha256(normalized.encode()).hexdigest()[:16]

    def _normalize_for_hash(self, url):
        """Normaliser l'URL pour un hash déterministe."""
        if not url:
            return ""
        parsed = urlparse(url)
        netloc = parsed.netloc.lower()
        if netloc.startswith('www.'):
            netloc = netloc[4:]
        path = parsed.path
        if path and path != '/' and path.endswith('/'):
            path = path[:-1]
        # On garde le scheme, netloc, path, query
        return f"{parsed.scheme}://{netloc}{path}?{parsed.query}"

    # --- Création / Récupération ---
    def get_job(self, job_id):
        """Récupérer un job par son ID."""
        if not self.redis.client:
            return None
        data = self.redis.client.hget('jobs:all', job_id)
        if data:
            return json.loads(data)
        return None

    def create_job(self, url, priority='normal'):
        """Créer un nouveau job (ou retourner l'existant)."""
        job_id = self.get_job_id(url)
        existing = self.get_job(job_id)

        if existing:
            return existing

        job = {
            'id': job_id,
            'url': url,
            'priority': priority,
            'state': JobState.QUEUED,
            'attempt': 0,
            'max_attempts': self.max_retries,
            'worker_id': None,
            'started_at': None,
            'finished_at': None,
            'error': None,
            'created_at': datetime.utcnow().isoformat(),
        }

        self._save_job(job)
        return job

    def _save_job(self, job):
        """Sauvegarder un job dans Redis."""
        if self.redis.client:
            self.redis.client.hset('jobs:all', job['id'], json.dumps(job))

    # --- Transitions d'état ---
    def claim(self, url, worker_id):
        """Un worker réclame un job. Retourne le job ou None si impossible."""
        job_id = self.get_job_id(url)
        job = self.get_job(job_id)

        if not job:
            job = self.create_job(url)

        # Vérifier si le job est déjà en cours par un autre worker
        if job['state'] == JobState.PROCESSING:
            # Vérifier si le lock a expiré (orphan)
            started = job.get('started_at')
            if started:
                elapsed = time.time() - datetime.fromisoformat(started).timestamp()
                if elapsed < self.max_processing_time:
                    logger.warning(f"   🔒 Job {job_id} déjà en cours par {job['worker_id']}")
                    return None
                else:
                    logger.warning(f"   🔄 Job {job_id} orphelin (>{self.max_processing_time}s), reprise")
            else:
                return None

        # Vérifier si déjà terminé
        if job['state'] in (JobState.SUCCESS, JobState.DEAD):
            logger.debug(f"   ⏭️ Job {job_id} déjà terminé ({job['state']})")
            return None

        # Claim
        job['state'] = JobState.PROCESSING
        job['worker_id'] = worker_id
        job['started_at'] = datetime.utcnow().isoformat()
        job['attempt'] += 1

        self._save_job(job)
        self.redis.client.sadd('jobs:processing', job_id)

        logger.info(f"   📋 Job {job_id} CLAIM par {worker_id} (attempt {job['attempt']})")
        return job

    def ack_success(self, job_id):
        """ACK : le job a terminé avec succès."""
        job = self.get_job(job_id)
        if not job:
            return False

        job['state'] = JobState.SUCCESS
        job['finished_at'] = datetime.utcnow().isoformat()
        job['error'] = None

        self._save_job(job)
        self.redis.client.srem('jobs:processing', job_id)

        logger.info(f"   ✅ Job {job_id} ACK SUCCESS")
        return True

    def ack_failure(self, job_id, error=None, retryable=True):
        """ACK : le job a échoué. Retourne True si retry, False si DLQ."""
        job = self.get_job(job_id)
        if not job:
            return False

        job['finished_at'] = datetime.utcnow().isoformat()
        job['error'] = str(error) if error else None

        self.redis.client.srem('jobs:processing', job_id)

        if retryable and job['attempt'] < job['max_attempts']:
            job['state'] = JobState.RETRY
            self._save_job(job)

            # Remettre dans la file d'attente
            self.redis.push_url(job['url'], job['priority'])
            logger.info(f"   🔁 Job {job_id} ACK FAIL → RETRY (attempt {job['attempt']}/{job['max_attempts']})")
            return True
        else:
            job['state'] = JobState.DEAD
            self._save_job(job)

            # Dead Letter Queue
            self.redis.client.rpush('jobs:dead', job_id)
            logger.error(f"   💀 Job {job_id} ACK FAIL → DEAD LETTER QUEUE")
            return False

    # --- Recovery ---
    def recover_orphans(self):
        """Récupérer les jobs orphelins (PROCESSING depuis trop longtemps)."""
        if not self.redis.client:
            return []

        recovered = []
        processing_ids = self.redis.client.smembers('jobs:processing')

        for job_id in processing_ids:
            job = self.get_job(job_id)
            if not job:
                self.redis.client.srem('jobs:processing', job_id)
                continue

            started = job.get('started_at')
            if not started:
                self.redis.client.srem('jobs:processing', job_id)
                continue

            elapsed = time.time() - datetime.fromisoformat(started).timestamp()

            if elapsed > self.max_processing_time:
                logger.warning(f"   🔄 Recovery : Job {job_id} orphelin depuis {int(elapsed)}s")

                # Remettre en retry
                self.redis.client.srem('jobs:processing', job_id)
                job['state'] = JobState.RETRY
                job['worker_id'] = None
                job['started_at'] = None
                self._save_job(job)

                self.redis.push_url(job['url'], job['priority'])
                recovered.append(job)

        if recovered:
            logger.info(f"📊 Recovery : {len(recovered)} jobs orphelins récupérés")

        return recovered

    # --- Stats ---
    def get_stats(self):
        """Statistiques du système de jobs."""
        if not self.redis.client:
            return {}

        all_jobs = self.redis.client.hlen('jobs:all')
        processing = self.redis.client.scard('jobs:processing')
        dead = self.redis.client.llen('jobs:dead')

        # Compter par état
        states = {}
        for job_data in self.redis.client.hvals('jobs:all'):
            job = json.loads(job_data)
            state = job.get('state', 'UNKNOWN')
            states[state] = states.get(state, 0) + 1

        return {
            'total_jobs': all_jobs,
            'processing': processing,
            'dead': dead,
            'by_state': states,
        }

    def get_dead_letter_queue(self, limit=10):
        """Récupérer les jobs de la DLQ."""
        if not self.redis.client:
            return []

        job_ids = self.redis.client.lrange('jobs:dead', 0, limit - 1)
        jobs = []
        for jid in job_ids:
            job = self.get_job(jid)
            if job:
                jobs.append(job)
        return jobs