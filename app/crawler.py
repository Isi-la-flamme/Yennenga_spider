import requests
import time
from urllib.parse import urljoin, urlparse, urlunparse
from bs4 import BeautifulSoup
from config import Config
import urllib3
import warnings

# Désactiver tous les warnings SSL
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
            
            # Reconstruire l'URL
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
            print(f"⚠️ Erreur de normalisation pour {url} : {e}")
            return url  # En cas d'erreur, retourner l'URL originale
    
    def crawl_url(self, url):
        """Crawler une URL et extraire les données"""
        print(f"🕷️ Crawling : {url}")
        
        # Vérifier si déjà visité
        if self.redis.is_visited(url):
            print(f"   ⏭️ Déjà visité : {url}")
            return None
        
        try:
            # Faire la requête HTTP
            response = self.session.get(
                url, 
                timeout=Config.REQUEST_TIMEOUT, 
                allow_redirects=True,
                verify=Config.VERIFY_SSL
            )
            
            status_code = response.status_code
            final_url = response.url  # URL finale après redirection
            
            # Normaliser les URLs pour comparaison
            normalized_old = self.normalize_url(url)
            normalized_new = self.normalize_url(final_url)
            
            # Gérer les redirections
            if normalized_old != normalized_new:
                print(f"   🔄 Redirection vers : {normalized_new}")
                
                # Marquer l'ancienne URL comme visitée
                self.redis.add_visited(url)
                
                # Ajouter la nouvelle URL normalisée si pas visitée
                if not self.redis.is_visited(normalized_new):
                    self.redis.push_url(normalized_new, 'high')
                    print(f"   📌 Nouvelle URL ajoutée : {normalized_new}")
                else:
                    print(f"   ⏭️ La nouvelle URL est déjà visitée")
                
                return None
            
            # Vérifier le statut
            if status_code != 200:
                print(f"   ⚠️ Status {status_code} pour {url}")
                if status_code in [500, 502, 503, 504]:
                    # Erreur serveur, on réessaie plus tard
                    self.redis.push_retry_url(url)
                return None
            
            # Vérifier la limite par site
            domain = urlparse(url).netloc
            if domain in self.site_page_count:
                if self.site_page_count[domain] >= Config.MAX_PAGES_PER_SITE:
                    print(f"   ⛔ Limite atteinte pour {domain} ({Config.MAX_PAGES_PER_SITE} pages)")
                    return None
            else:
                self.site_page_count[domain] = 0
            
            # Extraire les données
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Titre
            title = soup.title.string.strip() if soup.title else ""
            
            # Contenu (tout le texte visible)
            for script in soup(["script", "style"]):
                script.decompose()
            content = soup.get_text(separator=' ', strip=True)[:5000]
            
            # Extraire les liens
            links = self.extract_links(url, soup)
            
            # Stocker dans la base
            self.save_page(url, title, content, status_code, response.headers.get('content-type', ''))
            
            # Incrémenter le compteur de pages pour ce site
            self.site_page_count[domain] = self.site_page_count.get(domain, 0) + 1
            
            # Ajouter les nouveaux liens à Redis
            new_links = 0
            for link in links:
                if not self.redis.is_visited(link):
                    self.redis.push_url(link, 'normal')
                    new_links += 1
            
            # Marquer comme visité
            self.redis.add_visited(url)
            
            print(f"   ✅ {len(links)} liens trouvés, {new_links} nouveaux | Pages: {self.site_page_count[domain]}/{Config.MAX_PAGES_PER_SITE}")
            return {
                'url': url,
                'title': title,
                'links': len(links),
                'new_links': new_links,
                'status': status_code
            }
            
        except requests.exceptions.Timeout:
            print(f"   ⏰ Timeout pour {url} (après {Config.REQUEST_TIMEOUT}s)")
            self.redis.push_retry_url(url)
            
        except requests.exceptions.ConnectionError as e:
            print(f"   🔌 Erreur de connexion pour {url} : {e}")
            self.redis.push_retry_url(url)
            
        except requests.exceptions.SSLError as e:
            print(f"   🔒 Erreur SSL pour {url} : {e}")
            self.redis.push_retry_url(url)
            
        except Exception as e:
            print(f"   ❌ Erreur inattendue : {e}")
            self.redis.push_retry_url(url)
        
        return None
    
    def extract_links(self, base_url, soup):
        """Extraire tous les liens internes et absolus"""
        links = set()
        for a in soup.find_all('a', href=True):
            href = a['href']
            # Ignorer les liens vides ou javascript:
            if not href or href.startswith('javascript:') or href.startswith('#'):
                continue
            
            # Construire l'URL absolue
            full_url = urljoin(base_url, href)
            
            # Normaliser l'URL
            clean_url = self.normalize_url(full_url)
            if not clean_url:
                continue
            
            # Ignorer les fichiers binaires
            if self.is_binary_url(clean_url):
                continue
            
            # Garder seulement les URLs du même domaine
            if urlparse(clean_url).netloc == urlparse(base_url).netloc:
                links.add(clean_url)
        
        return list(links)
    
    def is_binary_url(self, url):
        """Vérifier si l'URL pointe vers un fichier binaire"""
        extensions = ['.jpg', '.jpeg', '.png', '.gif', '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.zip', '.rar', '.mp3', '.mp4', '.avi']
        return any(url.lower().endswith(ext) for ext in extensions)
    
    def save_page(self, url, title, content, status_code, content_type):
        """Sauvegarder une page dans la base de données"""
        if not self.db.conn:
            return
        
        try:
            cur = self.db.conn.cursor()
            
            # Vérifier si le site existe déjà
            domain = urlparse(url).netloc
            cur.execute("SELECT id FROM sites WHERE domain = %s", (domain,))
            site_row = cur.fetchone()
            
            if site_row:
                site_id = site_row[0]
                # Mettre à jour last_crawled
                cur.execute("UPDATE sites SET last_crawled = NOW() WHERE id = %s", (site_id,))
            else:
                # Créer le site
                cur.execute(
                    "INSERT INTO sites (domain, type, last_crawled) VALUES (%s, %s, NOW()) RETURNING id",
                    (domain, 'unknown')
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
            print(f"   💾 Erreur de sauvegarde : {e}")
            self.db.conn.rollback()