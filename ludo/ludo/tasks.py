from datetime import timedelta
from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    WebDriverException,
)
from webdriver_manager.chrome import ChromeDriverManager
import time

from .my_enum import TypeTransaction

from .utils import send_notification_to_device
from player.models import Participation, Partie, Visiteur
from django.template.defaultfilters import floatformat
from django.contrib.humanize.templatetags.humanize import intcomma
from django.utils import timezone
from django.db.models import Q, Sum, Value, F
from django.db.models.functions import Coalesce

import logging
import traceback

# Create a logger for this file
logger = logging.getLogger('ludo')

positions_base = [
    # Red base
    {"x": 67, "y": 67},  # 0
    {"x": 67, "y": 116},
    {"x": 117, "y": 67},
    {"x": 117, "y": 116},
    # Blue base
    {"x": 67, "y": 343},
    {"x": 67, "y": 392},
    {"x": 117, "y": 343},
    {"x": 117, "y": 392},
    # Green base
    {"x": 343, "y": 343},
    {"x": 392, "y": 392},
    {"x": 392, "y": 343},  # 10
    {"x": 343, "y": 392},
    # Yellow base
    {"x": 343, "y": 67},
    {"x": 392, "y": 116},
    {"x": 392, "y": 67},
    {"x": 343, "y": 116},
]

positions = [
    # Red base
    {"x": 67, "y": 67},  # 0
    {"x": 67, "y": 116},
    {"x": 117, "y": 67},
    {"x": 117, "y": 116},
    # Blue base
    {"x": 67, "y": 343},
    {"x": 67, "y": 392},
    {"x": 117, "y": 343},
    {"x": 117, "y": 392},
    # Green base
    {"x": 343, "y": 343},
    {"x": 392, "y": 392},
    {"x": 392, "y": 343},  # 10
    {"x": 343, "y": 392},
    # Yellow base
    {"x": 343, "y": 67},
    {"x": 392, "y": 116},
    {"x": 392, "y": 67},
    {"x": 343, "y": 116},
    # Map - starting from red field
    {"x": 45, "y": 200},
    {"x": 76, "y": 200},
    {"x": 107, "y": 200},
    {"x": 138, "y": 200},
    {"x": 169, "y": 200},  # 20

    {"x": 200, "y": 169},
    {"x": 200, "y": 138},
    {"x": 200, "y": 107},
    {"x": 200, "y": 76},
    {"x": 200, "y": 45},
    {"x": 200, "y": 14},
    # Top
    {"x": 230, "y": 14},
    {"x": 261, "y": 14},
    {"x": 261, "y": 45},
    {"x": 261, "y": 76},  # 30
    {"x": 261, "y": 107},
    {"x": 261, "y": 138},
    {"x": 261, "y": 169},

    {"x": 291, "y": 200},
    {"x": 321, "y": 200},
    {"x": 352, "y": 200},
    {"x": 383, "y": 200},
    {"x": 414, "y": 200},
    {"x": 445, "y": 200},
    # Right
    {"x": 445, "y": 230},  # 40

    {"x": 445, "y": 261},
    {"x": 414, "y": 261},
    {"x": 383, "y": 261},
    {"x": 352, "y": 261},
    {"x": 321, "y": 261},
    {"x": 291, "y": 261},

    {"x": 261, "y": 291},
    {"x": 261, "y": 322},
    {"x": 261, "y": 353},
    {"x": 261, "y": 384},  # 50
    {"x": 261, "y": 414},
    {"x": 261, "y": 445},
    # Bottom
    {"x": 230, "y": 445},

    {"x": 200, "y": 445},
    {"x": 200, "y": 414},
    {"x": 200, "y": 384},
    {"x": 200, "y": 353},
    {"x": 200, "y": 322},
    {"x": 200, "y": 291},

    {"x": 169, "y": 261},  # 60
    {"x": 138, "y": 261},
    {"x": 107, "y": 261},
    {"x": 76, "y": 261},
    {"x": 45, "y": 261},

    {"x": 15, "y": 261},
    # Left
    {"x": 15, "y": 231},  # 66
    # One behind red base
    {"x": 15, "y": 200},  # 67
    # Red end
    {"x": 45, "y": 231},  # 68
    {"x": 76, "y": 231},
    {"x": 107, "y": 231},
    {"x": 138, "y": 231},
    {"x": 169, "y": 231},
    {"x": 200, "y": 231},  # 73
    # Blue end
    {"x": 231, "y": 414},  # 74
    {"x": 231, "y": 384},
    {"x": 231, "y": 353},
    {"x": 231, "y": 322},
    {"x": 231, "y": 291},
    {"x": 231, "y": 260},  # 79
    # Green end
    {"x": 414, "y": 231},  # 80
    {"x": 383, "y": 231},
    {"x": 352, "y": 231},
    {"x": 321, "y": 231},
    {"x": 290, "y": 231},
    {"x": 259, "y": 231},  # 85
    # Yellow base
    {"x": 230, "y": 45},  # 86
    {"x": 230, "y": 76},
    {"x": 230, "y": 107},
    {"x": 230, "y": 138},
    {"x": 230, "y": 169},
    {"x": 230, "y": 200},  # 91
]

@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    # time_limit=300,   # 5 min
    autoretry_for=(),      # on gère nous-mêmes
    retry_backoff=True,
    retry_jitter=True,
)
def executer_bot_navigation(self, url_cible):
    """
    Tâche Celery Selenium robuste (safe worker).
    """
    driver = None
    print(f"🤖 Début bot → {url_cible}")

    try:
        # =============================
        # 1️⃣ SETUP CHROME
        # =============================
        chrome_options = Options()
        chrome_options.add_argument("--headless")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--window-size=1920,1080")

        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)

        wait = WebDriverWait(driver, 60)

        # =============================
        # 2️⃣ OUVERTURE PAGE
        # =============================
        driver.get(url_cible)
        print(f"📄 Page chargée : {driver.title}")

        # =============================
        # 3️⃣ IFRAME
        # =============================
        wait.until(EC.presence_of_element_located((By.ID, "gameFrame")))
        driver.switch_to.frame("gameFrame")
        print("🧩 Iframe OK")

        # =============================
        # 4️⃣ DÉS
        # =============================
        wait.until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "div[class^='Dice_container__']")
            )
        )
        print("🎲 Dés visibles")

        # =============================
        # 5️⃣ ROOT
        # =============================
        root = wait.until(EC.presence_of_element_located((By.ID, "root")))
        print("🌱 Root OK")

        # =============================
        # 6️⃣ CLIQUE SUR LES DÉS
        # =============================
        dice_divs = root.find_elements(By.CSS_SELECTOR, "div[class^='Dice_container__']")
        print(f"🎯 {len(dice_divs)} dés détectés")

        for i, div in enumerate(dice_divs, start=1):
            try:
                # 🔍 HTML AVANT
                html_avant = dump_html(driver, div, f"AVANT clic #{i}")
                driver.execute_script(
                    """
                    const r = arguments[0].getBoundingClientRect();
                    const x = r.left + r.width / 2;
                    const y = r.top + r.height / 2;
                    const el = document.elementFromPoint(x, y);
                    if (!el) return;
                    ['mousedown','mouseup','click'].forEach(t =>
                        el.dispatchEvent(new MouseEvent(t, {
                            bubbles:true,
                            cancelable:true,
                            clientX:x,
                            clientY:y
                        }))
                    );
                    """,
                    div,
                )
                time.sleep(0.6)
                # 🔍 HTML APRÈS
                html_apres = dump_html(driver, div, f"APRÈS clic #{i}")
            except Exception as e:
                print(f"⚠️ Dé non cliqué #{i} : {e}")

        print("✅ Dés traités")

        # =============================
        # 7️⃣ CANVAS
        # =============================
        canvas = wait.until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "canvas.canvas-container")
            )
        )

        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", canvas
        )
        time.sleep(0.5)
        print("🖼 Canvas prêt")

        # =============================
        # 8️⃣ CLIC SUR LES PIONS (JS)
        # =============================
        for i, pos in enumerate(positions_base, start=1):
            driver.execute_script(
                """
                const canvas = arguments[0];
                const x = arguments[1];
                const y = arguments[2];
                const rect = canvas.getBoundingClientRect();

                const cx = rect.left + x;
                const cy = rect.top + y;

                ['mousedown','mouseup','click'].forEach(type => {
                    canvas.dispatchEvent(new MouseEvent(type, {
                        bubbles: true,
                        cancelable: true,
                        clientX: cx,
                        clientY: cy
                    }));
                });
                """,
                canvas,
                pos["x"],
                pos["y"],
            )
            time.sleep(0.25)

        print(f"✅ {len(positions_base)} pions cliqués")

        # =============================
        # 9️⃣ SORTIE
        # =============================
        driver.switch_to.default_content()
        print("🏁 Bot terminé avec succès")

        return {
            "status": "success",
            "url": url_cible,
            "dice_clicked": len(dice_divs),
            "pawns_clicked": len(positions_base),
        }

    # ==================================================
    # 🔁 ERREURS TEMPORAIRES → RETRY
    # ==================================================
    except (TimeoutException, WebDriverException) as e:
        print(f"⚠️ Erreur Selenium (retry possible) : {e}")

        if self.request.retries < self.max_retries:
            raise self.retry(exc=e)

        print("❌ Max retries atteint")
        raise

    # ==================================================
    # ⏱ TIME LIMIT
    # ==================================================
    except SoftTimeLimitExceeded:
        print("⏱️ Time limit atteint")
        raise

    # ==================================================
    # ❌ ERREUR LOGIQUE → PAS DE RETRY
    # ==================================================
    except Exception as e:
        print(f"❌ Erreur fatale : {e}")
        raise

    # ==================================================
    # 🧹 CLEANUP
    # ==================================================
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass



def dump_html(driver, element, label):
    html = driver.execute_script(
        "return arguments[0].outerHTML;", element
    )
    print(f"\n🔍 HTML ({label}) :\n{html}\n")
    return html


@shared_task
def notification_partie_disponible(partie_code, url, type='new'):
    try:
        partie = (
            Partie.objects
            .select_related('config')
            .filter(
                code=partie_code,
                etat_demarrage=False,
                etat_validation=True,
                etat_suppression=False
            )
            .first()
        )

        if not partie:
            return

        if partie.places_disponibles >= partie.nombre_participants:
            return

        # Profils déjà occupés
        participations_en_cours = (
            Participation.objects
            .filter(
                partie__etat_fin=False,
                partie__etat_validation=True,
                partie__etat_suppression=False,
                etat_fin=False,
                etat_exclusion=False,
                etat_validation=True,
                etat_suppression=False
            )
            .values_list('profil_id', flat=True)
            .distinct()
        )

        # Visiteurs disponibles
        visiteurs = (
            Visiteur.objects
            .select_related('profil', 'profil__user')
            .filter(
                etat_validation=True,
                etat_suppression=False,
                profil__user__last_login__gte=timezone.now() - timedelta(days=7)
            )
            .exclude(
                profil_id__in=participations_en_cours
            )
            .filter(
                Q(last_notified_at__isnull=True) |
                Q(last_notified_at__lte=timezone.now() - timedelta(hours=2))
            )
            .order_by(
                '-profil__solde',              # 💰 priorité argent
                '-profil__user__last_login',   # 🔥 activité
                'last_notified_at'             # ⏳ anti-spam
            )  # 🔥 batch limité
        )
                            
        print(visiteurs)

        # Batch
        if type == 'new':
            visiteurs = visiteurs[:10]
        else:
            visiteurs = visiteurs[10:20]

        # Config sécurisée
        app_name = partie.config.app_name if partie.config else "Lucongo"
        currency = partie.config.currency if partie.config and partie.config.currency else "FCFA"

        mise = intcomma(floatformat(partie.montant_mise, -2))
        gain = intcomma(floatformat(partie.montant_cagnotte, -2))

        title = "🎯 Adversaire disponible maintenant !"

        body = (
            f"🎲 Un joueur t'attend sur {app_name} !\n"
            f"Mise : {mise} {currency}\n"
            f"Gain : {gain} {currency}\n"
            f"Touche pour jouer maintenant."
        )

        # Envoi optimisé
        for visiteur in visiteurs.iterator():
            send_notification_to_device(
                visiteur.visiteur_id,
                visiteur.profil.pk,
                title,
                body,
                url
            )
            
            visiteur.last_notified_at = timezone.now()
            visiteur.save(update_fields=['last_notified_at'])

    except Exception as e:
        logger.error('Echec notification_partie_disponible de : {} - {} ---------- {}'.format(partie_code, type, traceback.format_exc()))            
        raise e 