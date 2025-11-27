# monapp/tasks.py
import time
# Assurez-vous d'installer : pip install celery requests selenium webdriver-manager
import requests 
from celery import shared_task

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
# Importation pour gérer automatiquement le driver
from webdriver_manager.chrome import ChromeDriverManager
from selenium.common.exceptions import ElementNotInteractableException, WebDriverException, TimeoutException
from selenium.webdriver.common.action_chains import ActionChains



@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def executer_bot_navigation(self, url_cible="http://127.0.0.1:8001/"):
    """
    Tâche Celery qui agit comme un utilisateur indépendant en utilisant Selenium.
    """
    print(f"🤖 Début de l'action du bot pour l'URL : {url_cible}")
    driver = None
    
    try:
        # Configuration des options Chrome Headless (pas de fenêtre visible)
        chrome_options = Options()
        chrome_options.add_argument("--headless")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        # chrome_options.add_argument("--disable-gpu") # Souvent inutile sur les systèmes modernes
        chrome_options.add_argument("--window-size=1920,1080")

        # Initialisation du service et du driver
        # ChromeDriverManager installe la bonne version du driver automatiquement
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        
        # Ouvre la page cible avec Selenium (remplace le requests.get)
        driver.get(url_cible)
        print(f"🤖 Page ouverte. Titre : {driver.title}")

        # --- VOTRE LOGIQUE SELENIUM ---

        # Utiliser WebDriverWait pour attendre que l'iframe soit présent et basculer dedans
        wait = WebDriverWait(driver, 60)

        # 1. Attendre que l'iFrame soit présent et basculer vers lui
        # Cette ligne bascule le contexte du driver.
        wait.until(EC.frame_to_be_available_and_switch_to_it((By.ID, "gameFrame")))
        
        print("🤖 Basculé DANS l'iFrame 'gameFrame'")

        # --- AJOUTEZ CETTE LIGNE DE DÉBOGAGE ---
        driver.save_screenshot("screenshot_interieur_iframe.png")
        print("🤖 Capture d'écran de l'intérieur de l'iframe sauvegardée.")
        # --- FIN DU DÉBOGAGE ---

        # 2. Trouver le conteneur principal qui détient les divs ciblés.
        # ON UTILISE MAINTENANT 'driver.find_element' (au singulier)
        try:
            # On cherche l'ID 'root' DANS le contexte de l'iFrame
            conteneur_parent = wait.until(EC.presence_of_element_located((By.ID, "root")))
            print("✅ Conteneur parent #root trouvé.")
        except Exception as e:
            # Si presence_of_element_located échoue, il lève une TimeoutException,
            # et nous capturons cela ici.
            print(f"❌ Conteneur parent non trouvé (ID 'root'). Erreur: {e}")
            return {"status": "error", "message": "Conteneur parent non trouvé"}
            
        # 3. Trouver TOUS les divs à l'intérieur de ce conteneur
        # find_elements sur l'objet 'conteneur_parent' (l'élément WebElement)
        tous_les_divs = conteneur_parent.find_elements(By.TAG_NAME, "div")
        
        print(f"🤖 Total de divs trouvés dans le conteneur : {len(tous_les_divs)}")

        terme_specifique = "Dice_container__" # <-- Le début de votre nom de classe

        # 4. Itérer, filtrer et tenter le clic
        # ... (Boucle de clic inchangée) ...
        compteur_clics = 0
        for div in tous_les_divs:
            class_attribute = div.get_attribute("class") or ""

            if class_attribute.startswith(terme_specifique):
                print(f"👉 Div pertinent trouvé : {class_attribute}. Essai de clic...")
                try:
                    #div.click()
                    #driver.execute_script("arguments[0].click();", div)
                    actions = ActionChains(driver)
                    actions.move_to_element(div).click().perform()
                    compteur_clics += 1
                    print(f"✅ Clic ActionChains réussi sur l'élément.")
                    driver.save_screenshot("screenshot_after_click{}.png".format(compteur_clics))
                
                except (ElementNotInteractableException, WebDriverException) as e:
                    print(f"⚠️ Impossible de cliquer sur l'élément, passage au suivant.")
                    pass 

        print(f"✅ Itération terminée. Total de clics effectués : {compteur_clics}")

        # 5. Revenir au contexte principal si nécessaire
        driver.switch_to.default_content()
        print("🤖 Revenu au contenu principal.")

        # 6. Finalisation (inchangée)
        time.sleep(10)
        print("✅ Action du bot terminée avec succès.")
        return {"status": "success", "url": url_cible}
        
    except Exception as e:
        print(f"❌ Une erreur fatale est survenue : {e}")
        return {"status": "error", "message": str(e)}

    finally:
        if driver:
            driver.quit()

