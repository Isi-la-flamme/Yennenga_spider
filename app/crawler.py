import requests
import time
import urllib3
import warnings
import gc
import socket
import threading
from filters import ALLOWED_KEYWORDS, BLOCKED_EXTENSIONS, should_ignore_url, get_min_content_length, get_max_pages
from urllib.parse import urljoin, urlparse, urlunparse, parse_qs
from bs4 import BeautifulSoup
from config import Config
from logger import logger
from stats import stats
from robots import RobotsParser
from rate_limiter import RateLimiter
from ssrf_guard import SSRFGuard

# Désactiver les warnings SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings("ignore", category=urllib3.exceptions.InsecureRequestWarning)

class YennengaCrawler:
    def __init__(self, db, redis_client):
        self.db = db
        self.redis = redis_client
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': Config.USER_AGENT
        })
        self.visited_urls = set()
        self.site_page_count = {}  # Compter les pages par site
        self.robots = RobotsParser()  # 🆕 Parser robots.txt
        self.rate_limiter = RateLimiter(redis_client)  # 🆕 Rate limiter distribué
        self.ssrf_guard = SSRFGuard()  # 🆕 Protection SSRF
        self.stats = {
            'total_links_found': 0,
            'total_pages_crawled': 0,
            'total_errors': 0
        }

    def _heartbeat(self, url, stop_event, interval=30, timeout=60):
        """Thread daemon qui renouvelle le lock Redis toutes les N secondes.

        Évite que le lock expire pendant un traitement long (> 60s).
        S'arrête quand stop_event est signalé.
        """
        while not stop_event.is_set():
            stop_event.wait(interval)
            if not stop_event.is_set():
                renewed = self.redis.renew_lock(url, timeout=timeout)
                if not renewed:
                    # Le lock a expiré — le worker est probablement mort
                    # ou un autre worker a pris le relais
                    logger.warning(f"   💔 Heartbeat échoué pour {url} — lock perdu")
                    break

    def normalize_url(self, url):
        """Normaliser une URL pour éviter les duplications inutiles"""
        if not url:
            return None

        try:
            # Parse l'URL
            parsed = urlparse(url)

            # Ignorer les URLs avec des schémas non-HTTP
            if parsed.scheme not in ['http', 'https']:
                return None

            # Normaliser le chemin (enlever le slash final)
            path = parsed.path
            if path and path != '/' and path.endswith('/'):
                path = path[:-1]  # Enlever le slash final
            elif not path:
                path = '/'

            # Normaliser le host (enlever www. pour uniformiser)
            netloc = parsed.netloc.lower()
            if netloc.startswith('www.'):
                netloc = netloc[4:]

            # Reconstruire l'URL (garder la query string si utile)
            normalized = urlunparse((
                parsed.scheme,
                netloc,
                path,
                '',  # Pas de params
                parsed.query,  # Garder la query string
                ''   # Pas de fragment
            ))

            return normalized

        except Exception as e:
            logger.warning(f"⚠️ Erreur de normalisation pour {url} : {e}")
            return url  # En cas d'erreur, retourner l'URL originale

    def is_binary_url(self, url):
        """Vérifier si l'URL pointe vers un fichier binaire"""
        url_lower = url.lower()
        for ext in BLOCKED_EXTENSIONS:
            if url_lower.endswith(ext):
                return True
            # Vérifier aussi si l'extension est dans le chemin (ex: /images/photo.jpg)
            if f'{ext}' in url_lower:
                return True
        return False

    def should_crawl(self, url):
        """Vérifier si une URL doit être crawlée"""
        if not url:
            return False

        # Tout est géré par filters.py
        if should_ignore_url(url):
            logger.debug(f"   🚫 Ignoré par les filtres : {url}")
            return False

        # Vérifier les paramètres de tracking
        url_lower = url.lower()
        if 'utm_' in url_lower or 'fbclid' in url_lower or 'ref=' in url_lower:
            return False

        # Vérifier les anchors (#)
        if '#' in url:
            return False

        # Vérifier les URLs avec trop de paramètres
        parsed = urlparse(url)
        if parsed.query:
            params = parse_qs(parsed.query)
            if len(params) > 5:
                return False

        # Vérifier que le domaine est valide
        if not parsed.netloc:
            return False

        return True

    def should_save_page(self, content, title, url):
        """Vérifier si le contenu est assez riche pour être sauvegardé"""
        if not content and not title:
            return False

        # Nettoyer le contenu
        clean_content = content.strip() if content else ""
        clean_title = title.strip() if title else ""

        # Utiliser la longueur minimale spécifique au domaine
        min_length = get_min_content_length(url)

        # Ignorer les pages avec trop peu de contenu
        if len(clean_content) < min_length:
            logger.debug(f"   ⚠️ Contenu trop court ({len(clean_content)} caractères, min: {min_length})")
            return False

        # Ignorer les pages qui sont juste des titres ou des menus
        if len(clean_content) < 100 and len(clean_title) < 20:
            return False

        return True

    def extract_links(self, base_url, soup):
        """Extraire tous les liens avec filtrage amélioré"""
        links = set()

        # Normaliser le domaine de base (enlever www.)
        base_domain = urlparse(base_url).netloc
        if base_domain.startswith('www.'):
            base_domain = base_domain[4:]

        for a in soup.find_all('a', href=True):
            href = a['href']

            if not href or href.startswith('javascript:') or href.startswith('#'):
                continue

            full_url = urljoin(base_url, href)
            clean_url = self.normalize_url(full_url)

            if not clean_url:
                continue

            # Vérifier les filtres par domaine avant d'ajouter
            if should_ignore_url(clean_url):
                continue

            if not self.should_crawl(clean_url):
                continue

            # Normaliser le domaine du lien (enlever www.)
            link_domain = urlparse(clean_url).netloc
            if link_domain.startswith('www.'):
                link_domain = link_domain[4:]

            # Comparer les domaines normalisés
            if link_domain == base_domain:
                links.add(clean_url)

        return list(links)

    def get_domain_type(self, domain):
        """Déterminer le type de site (institution, privé, particulier)"""
        # Domaines institutionnels du Burkina Faso
        gov_domains = ['gov.bf', 'primature.gov.bf', 'assembleenationale.bf', 
                      'sig.gov.bf', 'cour-constitutionnelle.bf', 'cese.bf']

        edu_domains = ['univ-ouaga.bf', 'univ-bobo.bf', 'univ-koudougou.bf', 
                      'univ-fada.bf', 'univ-dedougou.bf', 'univ-tenkodogo.bf']

        if any(domain.endswith(gov) for gov in gov_domains):
            return 'institution'
        elif any(domain.endswith(edu) for edu in edu_domains):
            return 'education'
        elif domain.endswith('.org') or 'association' in domain:
            return 'association'
        elif domain.endswith('.com') or domain.endswith('.net'):
            return 'prive'
        else:
            return 'particulier'

    def crawl_url(self, url, attempt=1, job_id=None):
        """Crawler une URL avec gestion des tentatives"""
        # Protection contre les URLs None ou vides
        if not url or url == 'None' or not url.strip():
            logger.warning("URL vide ou None, ignorée")
            return None

        # Protection contre les URLs mal formées
        if not url.startswith(('http://', 'https://')):
            logger.warning(f"URL mal formée ignorée : {url}")
            return None

        if not self.redis.acquire_lock(url):
            logger.info(f"   🔒 URL déjà en cours de traitement par un autre worker")
            return None

        # Lancer le heartbeat pour renouveler le lock pendant le traitement
        stop_heartbeat = threading.Event()
        heartbeat_thread = threading.Thread(
            target=self._heartbeat,
            args=(url, stop_heartbeat),
            daemon=True,
            name=f"heartbeat-{url[:50]}"
        )
        heartbeat_thread.start()

        try:
            job_tag = f"[Job:{job_id}] " if job_id else ""
            logger.info(f"{job_tag}🕷️ Crawling : {url} (tentative {attempt}/{Config.MAX_RETRIES})")

            # Vérifier si déjà visité (sauf pour les retry)
            if attempt == 1 and self.redis.is_visited(url):
                logger.info(f"   ⏭️ Déjà visité : {url}")
                return None

            # Vérifier les filtres avant de crawler
            if not self.should_crawl(url):
                logger.info(f"   🚫 Filtré : {url}")
                self.redis.add_visited(url)
                return None

            # 🆕 Vérifier robots.txt
            if not self.robots.is_allowed(url):
                logger.info(f"   🤖 Bloqué par robots.txt : {url}")
                self.redis.add_visited(url)
                return None

            # 🆕 Récupérer le crawl-delay du robots.txt
            domain_crawl_delay = self.robots.get_crawl_delay(url)
            effective_delay = max(Config.CRAWL_DELAY, domain_crawl_delay)

            # Vérifier la limite spécifique au domaine
            domain = urlparse(url).netloc
            if domain.startswith('www.'):
                domain = domain[4:]
            max_pages = get_max_pages(url)

            if domain in self.site_page_count:
                if self.site_page_count[domain] >= max_pages:
                    logger.info(f"   ⛔ Limite atteinte pour {domain} ({max_pages} pages)")
                    self.redis.add_visited(url)
                    return None
            else:
                self.site_page_count[domain] = 0

            # 🆕 Vérifier la sécurité SSRF
            if not self.ssrf_guard.is_safe(url):
                reason = self.ssrf_guard.get_reason()
                logger.warning(f"   🛡️  SSRF bloqué : {reason}")
                self.redis.add_visited(url)
                return None

            # 🆕 Attendre le rate limit du domaine
            self.rate_limiter.wait_if_needed(url, crawl_delay=effective_delay)

            # Faire la requête HTTP
            response = self.session.get(
                url, 
                timeout=Config.REQUEST_TIMEOUT, 
                allow_redirects=True,
                verify=Config.VERIFY_SSL,
                stream=False
            )

            status_code = response.status_code
            final_url = response.url  # URL finale après redirection

            # Normaliser les URLs pour comparaison
            normalized_old = self.normalize_url(url)
            normalized_new = self.normalize_url(final_url)

            # Gérer les redirections
            if normalized_old != normalized_new:
                logger.info(f"   🔄 Redirection vers : {normalized_new}")

                # Marquer l'ancienne URL comme visitée
                self.redis.add_visited(url)

                # Ajouter la nouvelle URL normalisée si pas visitée
                if not self.redis.is_visited(normalized_new):
                    if self.should_crawl(normalized_new):
                        self.redis.push_url(normalized_new, 'high')
                        logger.info(f"   📌 Nouvelle URL ajoutée : {normalized_new}")
                    else:
                        logger.info(f"   🚫 Nouvelle URL filtrée : {normalized_new}")
                else:
                    logger.info(f"   ⏭️ La nouvelle URL est déjà visitée : {normalized_new}")

                return None

            # Gestion des statuts
            if status_code != 200:
                logger.warning(f"   ⚠️ Status {status_code} pour {url}")

                # Erreurs serveur : on réessaie plus tard (file différée)
                if status_code in [500, 502, 503, 504]:
                    if attempt < Config.MAX_RETRIES:
                        logger.info(f"   ⏳ Erreur serveur {status_code}, réessai dans 5 minutes")
                        self.redis.push_retry_delayed(url, attempt + 1, delay=300)
                        return None
                    else:
                        logger.error(f"   ❌ Abandon après {Config.MAX_RETRIES} tentatives")
                        self.redis.add_visited(url)
                        return None
                # Erreurs client (404, 403, etc.) : on abandonne
                else:
                    logger.info(f"   🚫 Erreur client, abandon : {url}")
                    self.redis.add_visited(url)
                    return None

            # Vérifier le type de contenu
            content_type = response.headers.get('content-type', '')
            if 'text/html' not in content_type:
                logger.info(f"   📄 Contenu non-HTML ignoré : {content_type}")
                self.redis.add_visited(url)
                return None

            # Extraire les données
            soup = BeautifulSoup(response.text, 'html.parser')

            # Titre
            title = soup.title.string.strip() if soup.title else ""

            # Contenu (tout le texte visible)
            for script in soup(["script", "style"]):
                script.decompose()
            content = soup.get_text(separator=' ', strip=True)[:5000]

            # Vérifier la qualité du contenu avec l'URL
            if not self.should_save_page(content, title, url):
                logger.info(f"   ⚠️ Contenu trop pauvre, ignoré : {url}")
                self.redis.add_visited(url)
                return None

            # Extraire les liens
            links = self.extract_links(url, soup)

            # Déterminer le type de site
            site_type = self.get_domain_type(domain)

            # Stocker dans la base
            try:
                self.save_page(url, title, content, status_code, content_type, site_type)

                # 🆕 Marquer le domaine comme crawlé (pour le rate limiter)
                self.rate_limiter.mark_crawled(url)
            except Exception as db_err:
                # 🔴 CRITIQUE : si la DB échoue, on ne marque PAS l'URL comme visitée
                # et on la remet en retry pour qu'un autre worker (ou plus tard) la retraite
                logger.error(f"   💾 Échec persistance DB pour {url} : {db_err}")
                logger.info(f"   🔄 Mise en retry de {url}")
                self.redis.push_retry_url(url, attempt)
                return None

            # Incrémenter le compteur de pages pour ce site
            self.site_page_count[domain] = self.site_page_count.get(domain, 0) + 1
            self.stats['total_pages_crawled'] += 1

            # Ajouter les nouveaux liens à Redis
            new_links = 0
            for link in links:
                if not self.redis.is_visited(link):
                    if self.should_crawl(link):
                        # Priorité plus haute pour les pages importantes
                        priority = 'high' if any(keyword in link.lower() for keyword in ALLOWED_KEYWORDS) else 'normal'
                        self.redis.push_url(link, priority)
                        new_links += 1

            # Marquer comme visité UNIQUEMENT si tout a réussi
            self.redis.add_visited(url)

            logger.info(f"   ✅ {job_tag}{len(links)} liens trouvés, {new_links} nouveaux | Pages: {self.site_page_count[domain]}/{Config.MAX_PAGES_PER_SITE}")

            # Nettoyer la mémoire
            soup.decompose()
            gc.collect()

            return {
                'url': url,
                'title': title,
                'links': len(links),
                'new_links': new_links,
                'status': status_code,
                'domain': domain,
                'type': site_type
            }

        except requests.exceptions.Timeout:
            logger.info(f"   ⏰ Timeout pour {url} (tentative {attempt}/{Config.MAX_RETRIES})")
            if attempt < Config.MAX_RETRIES:
                delay = min(Config.RETRY_DELAY * (Config.RETRY_BACKOFF ** (attempt - 1)), Config.MAX_RETRY_DELAY)
                logger.info(f"   🔁 Nouvelle tentative dans {delay}s")
                time.sleep(delay)
                return self.crawl_url(url, attempt + 1)
            else:
                logger.error(f"   ❌ Abandon après {Config.MAX_RETRIES} tentatives")
                self.redis.add_visited(url)
                self.stats['total_errors'] += 1
                return None

        except requests.exceptions.ConnectionError as e:
            logger.warning(f"   🔌 Erreur de connexion pour {url} : {e}")
            if attempt < Config.MAX_RETRIES:
                delay = min(Config.RETRY_DELAY * (Config.RETRY_BACKOFF ** (attempt - 1)), Config.MAX_RETRY_DELAY)
                logger.info(f"   🔁 Nouvelle tentative dans {delay}s")
                time.sleep(delay)
                return self.crawl_url(url, attempt + 1)
            else:
                logger.error(f"   ❌ Abandon après {Config.MAX_RETRIES} tentatives")
                self.redis.add_visited(url)
                self.stats['total_errors'] += 1
                return None

        except requests.exceptions.SSLError as e:
            error_msg = str(e)

            if "certificate verify failed" in error_msg or "CERTIFICATE_VERIFY_FAILED" in error_msg:
                if Config.VERIFY_SSL:
                    # En production (VERIFY_SSL=True) : certificat invalide = on abandonne
                    logger.warning(f"   🔒 Certificat SSL invalide pour {url} : {error_msg[:80]}")
                    logger.info(f"   🚫 URL abandonnée (certificat non valide)")
                    self.redis.add_visited(url)
                    self.stats['total_errors'] += 1
                    return None
                else:
                    # En dev (VERIFY_SSL=False) : ne devrait pas arriver, mais si c'est le cas
                    logger.warning(f"   🔒 Erreur SSL inattendue (VERIFY_SSL=False) : {error_msg[:80]}")
                    self.redis.add_visited(url)
                    return None
            else:
                # Autre erreur SSL (ex: handshake failure)
                logger.warning(f"   🔒 Erreur SSL pour {url} : {error_msg[:80]}")
                if attempt < Config.MAX_RETRIES:
                    delay = min(Config.RETRY_DELAY * (Config.RETRY_BACKOFF ** (attempt - 1)), Config.MAX_RETRY_DELAY)
                    logger.info(f"   🔁 Nouvelle tentative dans {delay}s")
                    time.sleep(delay)
                    return self.crawl_url(url, attempt + 1)
                else:
                    logger.error(f"   ❌ Abandon après {Config.MAX_RETRIES} tentatives")
                    self.redis.add_visited(url)
                    self.stats['total_errors'] += 1
                    return None

        except Exception as e:
            logger.error(f"   ❌ Erreur inattendue : {e}")
            if attempt < Config.MAX_RETRIES:
                delay = min(Config.RETRY_DELAY * (Config.RETRY_BACKOFF ** (attempt - 1)), Config.MAX_RETRY_DELAY)
                logger.info(f"   🔁 Nouvelle tentative dans {delay}s")
                time.sleep(delay)
                return self.crawl_url(url, attempt + 1)
            else:
                logger.error(f"   ❌ Abandon après {Config.MAX_RETRIES} tentatives")
                self.redis.add_visited(url)
                self.stats['total_errors'] += 1
                return None
        finally:
            # Arrêter le heartbeat
            stop_heartbeat.set()
            heartbeat_thread.join(timeout=5)
            # Libérer le lock Redis pour cette URL
            self.redis.release_lock(url)

    def save_page(self, url, title, content, status_code, content_type, site_type):
        """Sauvegarder une page dans la base de données.

        Lève une exception si la sauvegarde échoue — le caller DOIT gérer le retry.
        """
        if not self.db.conn:
            raise RuntimeError("Aucune connexion à la base de données")

        try:
            cur = self.db.conn.cursor()

            # Vérifier si le site existe déjà
            domain = urlparse(url).netloc
            cur.execute("SELECT id FROM sites WHERE domain = %s", (domain,))
            site_row = cur.fetchone()

            if site_row:
                site_id = site_row[0]
                # Mettre à jour last_crawled et type
                cur.execute(
                    "UPDATE sites SET last_crawled = NOW(), type = %s WHERE id = %s",
                    (site_type, site_id)
                )
            else:
                # Créer le site
                cur.execute(
                    "INSERT INTO sites (domain, type, last_crawled) VALUES (%s, %s, NOW()) RETURNING id",
                    (domain, site_type)
                )
                site_id = cur.fetchone()[0]

            # Insérer la page
            cur.execute("""
                INSERT INTO pages (url, title, content, status_code, content_type, site_id, crawled_at)
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (url) DO UPDATE SET
                    title = EXCLUDED.title,
                    content = EXCLUDED.content,
                    status_code = EXCLUDED.status_code,
                    content_type = EXCLUDED.content_type,
                    crawled_at = NOW()
            """, (url, title, content, status_code, content_type, site_id))

            self.db.conn.commit()
            cur.close()

        except Exception as e:
            # On fait le rollback MAIS on relance l'exception
            # pour que le caller sache que le job n'est pas terminé
            logger.error(f"   💾 Erreur de sauvegarde : {e}")
            try:
                self.db.conn.rollback()
            except Exception:
                pass
            raise  # 🔴 CRITIQUE : relancer pour que le job soit retryé

    def get_stats(self):
        """Retourner les statistiques du crawler"""
        return self.stats

    def get_site_stats(self):
        """Retourner les statistiques par site"""
        return self.site_page_count