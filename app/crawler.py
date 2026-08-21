import requests
import time
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from config import Config

class YennengaCrawler:
    def __init__(self, db, redis_client):
        self.db = db
        self.redis = redis_client
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': Config.USER_AGENT
        })
        self.visited_urls = set()
    
    def crawl_url(self, url):
        """Crawler une URL et extraire les données"""
        print(f"🕷️ Crawling : {url}")
        
        # Vérifier si déjà visité
        if self.redis.is_visited(url):
            print(f"   ⏭️ Déjà visité : {url}")
            return None
        
        try:
            # Faire la requête HTTP
            response = self.session.get(url, timeout=Config.TIMEOUT)
            status_code = response.status_code
            
            if status_code != 200:
                print(f"   ⚠️ Status {status_code} pour {url}")
                return None
            
            # Extraire les données
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Titre
            title = soup.title.string.strip() if soup.title else ""
            
            # Contenu (tout le texte visible)
            for script in soup(["script", "style"]):
                script.decompose()
            content = soup.get_text(separator=' ', strip=True)[:5000]  # Limite pour la base
            
            # Extraire les liens
            links = self.extract_links(url, soup)
            
            # Stocker dans la base
            self.save_page(url, title, content, status_code, response.headers.get('content-type', ''))
            
            # Ajouter les nouveaux liens à Redis
            for link in links:
                if not self.redis.is_visited(link):
                    self.redis.push_url(link)
            
            # Marquer comme visité
            self.redis.add_visited(url)
            
            print(f"   ✅ {len(links)} liens trouvés, {len([l for l in links if not self.redis.is_visited(l)])} nouveaux")
            return {
                'url': url,
                'title': title,
                'links': links,
                'status': status_code
            }
            
        except requests.exceptions.Timeout:
            print(f"   ⏰ Timeout pour {url}")
            self.handle_error(url, "timeout")
        except requests.exceptions.ConnectionError:
            print(f"   🔌 Erreur de connexion pour {url}")
            self.handle_error(url, "connection")
        except Exception as e:
            print(f"   ❌ Erreur inattendue : {e}")
            self.handle_error(url, str(e))
        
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
            
            # Garder seulement les URLs du même domaine
            if urlparse(full_url).netloc == urlparse(base_url).netloc:
                # Nettoyer l'URL (enlever fragments, etc.)
                parsed = urlparse(full_url)
                clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
                if parsed.query:
                    clean_url += f"?{parsed.query}"
                
                # Ignorer les images, pdf, etc.
                if not self.is_binary_url(clean_url):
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
    
    def handle_error(self, url, error_type):
        """Gérer les erreurs (réessayer plus tard)"""
        # On pourrait implémenter une logique de retry ici
        # Pour l'instant, on marque juste comme "à réessayer plus tard"
        retry_key = f"urls:retry:{error_type}"
        self.redis.client.rpush(retry_key, url)