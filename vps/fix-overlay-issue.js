// Fix for DaveAI UI overlay blocking interactions
// Add this to the browser console or inject into the page

(function() {
    // Remove blocking overlays
    const overlays = [
        '#intro-ov',
        '.dc-label',
        '#device-mode-selector',
        '.dm-overlay'
    ];

    overlays.forEach(selector => {
        const el = document.querySelector(selector);
        if (el) {
            el.style.display = 'none';
            el.style.pointerEvents = 'none';
            console.log(`✓ Removed overlay: ${selector}`);
        }
    });

    // Ensure main content is clickable
    const main = document.querySelector('#main');
    if (main) {
        main.style.position = 'relative';
        main.style.zIndex = '1000';
    }

    console.log('✓ UI overlay fix applied');
})();
