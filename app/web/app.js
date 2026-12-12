const statusBox = document.querySelector('#status');
const login = document.querySelector('#login');
const authorize = document.querySelector('#authorize');
const message = document.querySelector('#message');
const callback = document.querySelector('#callback');
const labels = {starting: 'Uruchamianie aplikacji…', awaiting_login: 'Oczekuje na połączenie konta Twitch', verifying: 'Potwierdzam sesję z Twitch…', authenticated: 'Konto Twitch połączone. Sprawdź kampanie w panelu.'};
async function refresh() {
  try {
    const response = await fetch('api/state', {cache: 'no-store'});
    if (!response.ok) throw new Error();
    const state = await response.json();
    statusBox.textContent = labels[state.status] || 'Nieznany stan połączenia';
    login.hidden = state.status !== 'awaiting_login';
    if (state.authorize_url) authorize.href = state.authorize_url;
    statusBox.classList.toggle('connected', state.status === 'authenticated');
  } catch { statusBox.textContent = 'Brak połączenia z aplikacją. Spróbuję ponownie.'; }
}
document.querySelector('#callback-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector('button');
  button.disabled = true;
  message.textContent = '';
  try {
    const response = await fetch('api/login', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-WoT-Request': '1'}, body: JSON.stringify({callback: callback.value.trim()})});
    callback.value = '';
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Nie udało się połączyć konta.');
    message.textContent = 'Sesja przyjęta. Potwierdzam połączenie…';
    await refresh();
  } catch (error) { callback.value = ''; message.textContent = error.message || 'Błąd połączenia.'; }
  finally { button.disabled = false; }
});
refresh();
setInterval(refresh, 4000);

async function refreshRuntime() {
  const status = document.querySelector('#runtime-status');
  const progress = document.querySelector('#runtime-progress');
  try {
    const response = await fetch('api/runtime', {cache: 'no-store'});
    if (!response.ok) throw new Error();
    const runtime = await response.json();
    const phases = {starting: 'Uruchamianie', waiting: 'Czekam na kwalifikujący się stream', watching: 'Wybrany kanał', stalled: 'Brak potwierdzonego postępu od pięciu minut', error: 'Błąd działania'};
    status.textContent = (phases[runtime.phase] || 'Brak danych') + (runtime.watching ? ' · ' + runtime.watching : '');
    progress.textContent = (runtime.progress || []).map(drop => drop.campaign + ' · ' + drop.drop + ' · ' + drop.minutes + '/' + drop.required + ' min' + (drop.claimed ? ' · odebrany' : '')).join('\n');
  } catch { status.textContent = 'Nie udało się sprawdzić minera'; }
}
refreshRuntime();
setInterval(refreshRuntime, 5000);
