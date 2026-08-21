import psycopg2
from psycopg2.extras import RealDictCursor
from config import Config

class Database:
    def __init__(self):
        self.conn = None
    
    def connect(self):
        """Établir la connexion à Postgres"""
        try:
            self.conn = psycopg2.connect(
                host=Config.POSTGRES_HOST,
                port=Config.POSTGRES_PORT,
                user=Config.POSTGRES_USER,
                password=Config.POSTGRES_PASSWORD,
                database=Config.POSTGRES_DB
            )
            print("✅ Connexion Postgres établie")
            return True
        except Exception as e:
            print(f"❌ Erreur de connexion Postgres : {e}")
            return False
    
    def init_tables(self):
        """Créer les tables si elles n'existent pas"""
        if not self.conn:
            return False
        
        cur = self.conn.cursor()
        
        # Table des sites
        cur.execute("""
            CREATE TABLE IF NOT EXISTS sites (
                id SERIAL PRIMARY KEY,
                domain VARCHAR(255) UNIQUE NOT NULL,
                type VARCHAR(50) DEFAULT 'unknown',
                last_crawled TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        
        # Table des pages
        cur.execute("""
            CREATE TABLE IF NOT EXISTS pages (
                id SERIAL PRIMARY KEY,
                url TEXT UNIQUE NOT NULL,
                title TEXT,
                content TEXT,
                status_code INTEGER,
                content_type VARCHAR(100),
                crawled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                site_id INTEGER REFERENCES sites(id) ON DELETE CASCADE
            );
        """)
        
        # Table des liens
        cur.execute("""
            CREATE TABLE IF NOT EXISTS links (
                id SERIAL PRIMARY KEY,
                from_url TEXT NOT NULL,
                to_url TEXT NOT NULL,
                found_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        
        # Index pour les performances
        cur.execute("CREATE INDEX IF NOT EXISTS idx_pages_url ON pages(url);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_pages_crawled_at ON pages(crawled_at);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_links_from_url ON links(from_url);")
        
        self.conn.commit()
        cur.close()
        print("✅ Tables créées/vérifiées avec succès")
        return True
    
    def close(self):
        if self.conn:
            self.conn.close()
            print("🔒 Connexion Postgres fermée")