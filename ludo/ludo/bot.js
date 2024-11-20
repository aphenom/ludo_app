const { chromium } = require('playwright');

// Vérifie si une URL est fournie en argument
const url = process.argv[2];
if (!url) {
    console.error('Erreur : l\'URL est requise !');
    process.exit(1);
}

(async () => {
    console.log(`Démarrage du bot pour l'URL : ${url}`);
    try {
        const browser = await chromium.launch({
            headless: true,
            args: ['--no-sandbox', '--disable-setuid-sandbox']
        });
        const context = await browser.newContext();
        const page = await context.newPage();

        // Accès à la page
        await page.goto(url, { waitUntil: 'load', timeout: 120000 });
        console.log('Bot démarré et connecté à l’URL.');

        // Garder l'instance active pendant une période (par exemple, 24 heures)
        await new Promise(resolve => setTimeout(resolve, 24 * 60 * 60 * 1000));

        await browser.close();
        console.log('Bot arrêté après 24 heures.');
    } catch (error) {
        console.error('Erreur lors du démarrage du bot :', error);
    }
})();