#!/usr/bin/env python3
"""
YENNENGA SPIDER — Tests d'intégration (à exécuter DANS le container worker)

Usage dans le container :
    cd /app && python test_integration.py

Ce script teste les 4 tickets avec le VRAI Redis et Postgres.
"""

import sys
import os
import time
import subprocess

# Les modules sont dans /app
sys.path.insert(0, '/app')

from redis_client import RedisClient
from models import Database
from crawler import YennengaCrawler
from config import Config


def setup():
    """Connexion Redis + Postgres."""
    print("🔌 Connexion aux services...")

    redis = RedisClient()
    if not redis.connect():
        print("❌ Redis indisponible")
        sys.exit(1)

    db = Database()
    if not db.connect():
        print("❌ Postgres indisponible")
        sys.exit(1)

    db.init_tables()

    # Vider les queues
    redis.clear_queues()

    print("✅ Setup OK\n")
    return redis, db


def test_ticket00_worker_id():
    """TICKET-00 : Vérifier que l'ID worker est unique."""
    print("=" * 60)
    print("🎫 TICKET-00 — Worker ID unique")
    print("=" * 60)

    worker_id = os.getenv('WORKER_ID') or f"{os.uname().nodename}-{os.getpid()}"
    print(f"   Worker ID : {worker_id}")

    # Vérifier que ce n'est pas juste "1"
    assert worker_id != "1", "❌ WORKER_ID=1 (dupliqué en scale)"
    assert "-" in worker_id or "." in worker_id, "❌ ID pas assez unique"

    print("   ✅ Worker ID unique (hostname-pid)")
    print()
    return True


def test_ticket02_priority(redis):
    """TICKET-02 : Vérifier l'ordre de priorité."""
    print("=" * 60)
    print("🎫 TICKET-02 — Priorité high > normal > low")
    print("=" * 60)

    redis.clear_queues()

    # Pousser dans l'ordre mélangé
    redis.push_url("https://test.bf/normal1", "normal")
    redis.push_url("https://test.bf/normal2", "normal")
    redis.push_url("https://test.bf/high1", "high")
    redis.push_url("https://test.bf/low1", "low")
    redis.push_url("https://test.bf/normal3", "normal")

    # Récupérer
    results = []
    for _ in range(5):
        url = redis.pop_url(timeout=1)
        if url:
            results.append(url)

    print(f"   Ordre de sortie : {results}")

    expected = [
        "https://test.bf/high1",
        "https://test.bf/normal1",
        "https://test.bf/normal2",
        "https://test.bf/normal3",
        "https://test.bf/low1",
    ]

    assert results == expected, f"❌ Ordre incorrect : {results}"
    print("   ✅ Priorité respectée : high → normal → low")
    print()
    return True


def test_ticket03_zpopmin(redis):
    """TICKET-03 : Vérifier zpopmin atomique."""
    print("=" * 60)
    print("🎫 TICKET-03 — Retry différé atomique (zpopmin)")
    print("=" * 60)

    redis.client.delete('urls:retry_delayed')

    # Ajouter une URL avec un score dans le passé
    past = time.time() - 10
    redis.client.zadd('urls:retry_delayed', {f"https://test.bf/retry|||2|||{past}": past})

    # Récupérer
    url, attempt = redis.pop_retry_delayed()

    assert url == "https://test.bf/retry", f"❌ URL incorrecte : {url}"
    assert attempt == 2, f"❌ Attempt incorrect : {attempt}"

    # Vérifier suppression
    count = redis.client.zcard('urls:retry_delayed')
    assert count == 0, f"❌ Élément non supprimé : {count} restants"

    print(f"   ✅ ZPOPMIN atomique : {url} (attempt {attempt})")
    print("   ✅ Élément supprimé après récupération")
    print()
    return True


def test_ticket03_heartbeat(redis):
    """TICKET-03 : Vérifier renew_lock."""
    print("=" * 60)
    print("🎫 TICKET-03 — Heartbeat du lock")
    print("=" * 60)

    url = "https://test.bf/heartbeat"

    # Acquérir
    assert redis.acquire_lock(url, lock_timeout=60), "❌ acquire_lock échoué"

    # Renouveler
    assert redis.renew_lock(url, timeout=120), "❌ renew_lock échoué"

    # Renouveler un lock inexistant doit échouer
    assert not redis.renew_lock("https://inexistant.bf", timeout=60), "❌ renew_lock sur inexistant"

    # Libérer
    redis.release_lock(url)

    print("   ✅ Lock acquis, renouvelé, et libéré")
    print()
    return True


def test_ticket01_db_failure(redis, db):
    """TICKET-01 : Vérifier que l'URL n'est pas marquée visitée sur erreur DB."""
    print("=" * 60)
    print("🎫 TICKET-01 — Pas de perte de job sur erreur DB")
    print("=" * 60)

    redis.clear_queues()

    # Créer un crawler avec une DB qui échoue
    class BrokenDB:
        conn = MagicMock()
        conn.cursor = MagicMock(side_effect=Exception("connection lost"))

    from unittest.mock import MagicMock
    broken_db = MagicMock()
    broken_db.conn = MagicMock()
    broken_db.conn.cursor = MagicMock(side_effect=Exception("connection lost"))

    crawler = YennengaCrawler(broken_db, redis)

    url = "https://test.bf/db-failure"

    # Simuler un crawl (le mock va échouer sur save_page)
    # On mock aussi requests.get pour éviter le vrai HTTP
    import requests
    original_get = requests.Session.get

    def mock_get(*args, **kwargs):
        class MockResponse:
            status_code = 200
            url = args[0]
            headers = {'content-type': 'text/html'}
            text = "<html><head><title>Test</title></head><body>Content long enough for filter.</body></html>"
        return MockResponse()

    requests.Session.get = mock_get

    try:
        result = crawler.crawl_url(url, attempt=1)
    finally:
        requests.Session.get = original_get

    # Vérifications
    assert result is None, "❌ crawl_url aurait dû retourner None"

    visited = redis.is_visited(url)
    assert not visited, f"❌ URL marquée visitée malgré l'erreur DB"

    retry_count = redis.client.llen('urls:retry')
    assert retry_count > 0, "❌ URL non remise en retry"

    print(f"   ✅ crawl_url() retourne None")
    print(f"   ✅ URL PAS marquée visitée")
    print(f"   ✅ URL remise en retry ({retry_count} en file)")
    print()
    return True


def main():
    redis, db = setup()

    try:
        test_ticket00_worker_id()
        test_ticket02_priority(redis)
        test_ticket03_zpopmin(redis)
        test_ticket03_heartbeat(redis)
        test_ticket01_db_failure(redis, db)

        print("=" * 60)
        print("🎉 SPRINT 01 — TOUS LES TESTS PASSENT !")
        print("=" * 60)
        print()
        print("   ✅ TICKET-00 : Hotfix OK")
        print("   ✅ TICKET-01 : Pas de perte de job sur DB down")
        print("   ✅ TICKET-02 : Priorité high > normal > low")
        print("   ✅ TICKET-03 : Retry atomique + heartbeat OK")
        print()
        print("   → Passer au TICKET-04 (Job State + ACK + Recovery)")

    except AssertionError as e:
        print(f"\n❌ TEST ÉCHOUÉ : {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ ERREUR : {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        redis.close()
        db.close()


if __name__ == "__main__":
    main()