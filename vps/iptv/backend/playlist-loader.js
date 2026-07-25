const fs = require('fs');
const path = require('path');
const axios = require('axios');

// Configuration
const EXTERNAL_SOURCES = path.join(__dirname, '../playlists/external-sources.json');
const CHANNELS_DB = path.join(__dirname, '../data/channels.json');

// Ensure data directory exists
const dataDir = path.dirname(CHANNELS_DB);
if (!fs.existsSync(dataDir)) {
    fs.mkdirSync(dataDir, { recursive: true });
}

// Load external M3U playlist
async function loadM3UPlaylist(url) {
    try {
        console.log(`Loading M3U from: ${url}`);
        const response = await axios.get(url, { timeout: 30000 });
        const content = response.data;

        // Parse M3U
        const channels = [];
        const lines = content.split('\n');
        let currentChannel = null;

        for (const line of lines) {
            const trimmed = line.trim();

            if (trimmed.startsWith('#EXTINF:')) {
                // Parse channel info
                const nameMatch = trimmed.match(/tvg-name="([^"]+)"/);
                const logoMatch = trimmed.match(/tvg-logo="([^"]+)"/);
                const groupMatch = trimmed.match(/group-title="([^"]+)"/);

                // Extract name from trailing text if no tvg-name
                let name = nameMatch ? nameMatch[1] : trimmed.split(',').pop();

                currentChannel = {
                    id: channels.length,
                    name: name,
                    url: null,
                    avatar: logoMatch ? logoMatch[1] : null,
                    group: groupMatch ? groupMatch[1] : 'General',
                    mode: 'proxy'
                };
            } else if (trimmed && !trimmed.startsWith('#') && currentChannel) {
                // This is the URL line
                currentChannel.url = trimmed;
                channels.push(currentChannel);
                currentChannel = null;
            }
        }

        console.log(`Parsed ${channels.length} channels from M3U`);
        return channels;
    } catch (error) {
        console.error(`Failed to load M3U: ${error.message}`);
        return [];
    }
}

// Save channels to database
function saveChannels(channels) {
    fs.writeFileSync(CHANNELS_DB, JSON.stringify(channels, null, 2));
    console.log(`Saved ${channels.length} channels to ${CHANNELS_DB}`);
}

// Load existing channels
function loadExistingChannels() {
    if (fs.existsSync(CHANNELS_DB)) {
        return JSON.parse(fs.readFileSync(CHANNELS_DB, 'utf8'));
    }
    return [];
}

// Merge channels avoiding duplicates
function mergeChannels(existing, newChannels) {
    const seen = new Set(existing.map(c => c.url));
    const merged = [...existing];

    for (const channel of newChannels) {
        if (!seen.has(channel.url)) {
            channel.id = merged.length;
            merged.push(channel);
            seen.add(channel.url);
        }
    }

    return merged;
}

// Main loader
async function main() {
    console.log('IPTV Playlist Loader');
    console.log('====================');

    // Load external sources config
    if (!fs.existsSync(EXTERNAL_SOURCES)) {
        console.log('No external sources config found');
        return;
    }

    const config = JSON.parse(fs.readFileSync(EXTERNAL_SOURCES, 'utf8'));
    const existingChannels = loadExistingChannels();

    let allNewChannels = [];

    for (const source of config.sources) {
        if (!source.enabled) continue;

        console.log(`\nProcessing source: ${source.name}`);

        if (source.type === 'm3u') {
            const channels = await loadM3UPlaylist(source.url);
            allNewChannels = allNewChannels.concat(channels);
        }
    }

    // Merge with existing
    const merged = mergeChannels(existingChannels, allNewChannels);

    // Save
    saveChannels(merged);

    console.log(`\nTotal channels: ${merged.length}`);
    console.log('Done!');
}

// Run if called directly
if (require.main === module) {
    main().catch(console.error);
}

module.exports = { loadM3UPlaylist, saveChannels, mergeChannels };
