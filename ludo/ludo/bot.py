# bot.py
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

def start_game_bot():
    chrome_options = Options()
    chrome_options.add_argument("--headless")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    
    driver = webdriver.Chrome(options=chrome_options)
    
    # Remplacez par l'URL de votre jeu
    game_url = 'https://votre-domaine.com/chemin-vers-jeu-construct3'
    driver.get(game_url)
    
    # Simule une interaction si nécessaire
    # start_button = driver.find_element_by_id("start-button")
    # start_button.click()
    
    print("Bot démarré en tant qu'hôte")
    return driver
