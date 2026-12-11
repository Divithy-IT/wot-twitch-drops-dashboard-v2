const statusLine = document.querySelector('#status');
const player = document.querySelector('#player');
const direct = document.querySelector('#direct');
const smallScreen = matchMedia('(max-width: 439px)');
const labels = {worldoftanks: 'World of Tanks', dakillzor: 'Dakillzor'};
let current;

function show(channel, status) {
  statusLine.textContent = status;
  direct.hidden = !channel;
  if (channel) direct.href = 'https://www.twitch.tv/' + channel;
  const embedded = smallScreen.matches ? null : channel;
  if (current === embedded) return;
  current = embedded;
  player.replaceChildren();
  if (!embedded) return;
  const frame = document.createElement('iframe');
  const query = new URLSearchParams({channel, parent: location.hostname, autoplay: 'true'});
  frame.src = 'https://player.twitch.tv/?' + query;
  frame.title = labels[channel];
  frame.allow = 'autoplay; fullscreen';
  frame.allowFullscreen = true;
  player.append(frame);
}

async function refresh() {
  try {
    const response = await fetch('status.json', {cache: 'no-store', signal: AbortSignal.timeout(10000)});
    if (!response.ok) throw new Error();
    const {channel, checked} = await response.json();
    if (!Number.isFinite(checked) || Date.now() / 1000 - checked > 105 ||
        (channel !== null && !Object.hasOwn(labels, channel))) throw new Error();
    show(channel, channel ? labels[channel] + ' nadaje na żywo.' : 'Czekam na transmisję.');
  } catch {
    show(null, 'Status Twitch jest chwilowo niedostępny.');
  }
}
refresh();
setInterval(refresh, 15000);
smallScreen.addEventListener('change', refresh);
