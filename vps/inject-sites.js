// Injects all 22 subdomains into DaveAI Sites panel
// Run this in browser console on daveai.tech

(function() {
    const allSites = [
        { id: 'daveai', name: 'daveai.tech', url: 'https://daveai.tech', status: 'live', icon: '🌐' },
        { id: 'api', name: 'api.daveai.tech', url: 'https://api.daveai.tech', status: 'live', icon: '🔌' },
        { id: 'auth', name: 'auth.daveai.tech', url: 'https://auth.daveai.tech', status: 'live', icon: '🔒' },
        { id: 'voice', name: 'voice.daveai.tech', url: 'https://voice.daveai.tech', status: 'live', icon: '🎙️' },
        { id: 'openhands', name: 'openhands.daveai.tech', url: 'https://openhands.daveai.tech', status: 'live', icon: '🤖' },
        { id: 'hermestv', name: 'hermestv.daveai.tech', url: 'https://hermestv.daveai.tech', status: 'live', icon: '📺' },
        { id: 'iptv', name: 'iptv.daveai.tech', url: 'https://iptv.daveai.tech', status: 'live', icon: '📡' },
        { id: 'ai', name: 'ai.daveai.tech', url: 'https://ai.daveai.tech', status: 'live', icon: '🧠' },
        { id: 'llm', name: 'llm.daveai.tech', url: 'https://llm.daveai.tech', status: 'live', icon: '🤖' },
        { id: 'diy', name: 'diy.daveai.tech', url: 'https://diy.daveai.tech', status: 'live', icon: '🔧' },
        { id: 'hermes-webui', name: 'hermes-webui.daveai.tech', url: 'https://hermes-webui.daveai.tech', status: 'live', icon: '💬' },
        { id: 'docs', name: 'docs.daveai.tech', url: 'https://docs.daveai.tech', status: 'pending', icon: '📚' },
        { id: 'db', name: 'db.daveai.tech', url: 'https://db.daveai.tech', status: 'pending', icon: '🗄️' },
        { id: 'monitor', name: 'monitor.daveai.tech', url: 'https://monitor.daveai.tech', status: 'pending', icon: '📊' },
        { id: 'git', name: 'git.daveai.tech', url: 'https://git.daveai.tech', status: 'pending', icon: '🌿' },
        { id: 'apps', name: 'apps.daveai.tech', url: 'https://apps.daveai.tech', status: 'live', icon: '📱' },
        { id: 'fleet', name: 'fleet.daveai.tech', url: 'https://fleet.daveai.tech', status: 'pending', icon: '🚀' },
        { id: 'ws', name: 'ws.daveai.tech', url: 'https://ws.daveai.tech', status: 'pending', icon: '⚡' },
        { id: 'staging', name: 'staging.daveai.tech', url: 'https://staging.daveai.tech', status: 'live', icon: '🧪' },
        { id: 'dev', name: 'dev.daveai.tech', url: 'https://dev.daveai.tech', status: 'live', icon: '💻' },
        { id: 'game', name: 'game.daveai.tech', url: 'https://game.daveai.tech', status: 'live', icon: '🎮' },
        { id: 'hermes3d', name: 'hermes3d.daveai.tech', url: 'https://hermes3d.daveai.tech', status: 'pending', icon: '🎲' }
    ];

    // Find sites container
    const container = document.querySelector('.fp-sites-list, [class*="sites-list"]');
    if (!container) {
        console.error('Sites container not found');
        return;
    }

    // Clear existing sites
    container.innerHTML = '';

    // Add all sites
    allSites.forEach(site => {
        const el = document.createElement('div');
        el.className = 'fp-site-item';
        el.innerHTML = `
            <div class="fp-site-icon">${site.icon}</div>
            <div class="fp-site-name">${site.name}</div>
            <div class="fp-site-status fp-site-status--${site.status}">${site.status}</div>
        `;
        el.onclick = () => window.open(site.url, '_blank');
        container.appendChild(el);
    });

    console.log(`✓ Injected ${allSites.length} sites into panel`);
})();
