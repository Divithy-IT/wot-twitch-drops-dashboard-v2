# Wdrożenie — 2026-12-11

- Host: istniejący VPS użytkownika.
- Repo robocze: `/root/wot-twitch-drops-dashboard-v2`.
- Wdrożenie: `/opt/wot-twitch-drops-dashboard-v2`.
- Projekt Compose: `wot-drops-v2`, usługa `miner`.
- Strona: `https://lemanczyk-it.pl/world-of-tanks-dropy/`.
- Panel noVNC: `https://lemanczyk-it.pl/world-of-tanks-dropy/panel/`.
- Poprzedni adres: `https://gry.lemanczyk-it.pl/wot/` — przekierowanie 302.
- Nginx: fragmenty w `/etc/nginx/snippets/world-of-tanks-dropy.conf` i `legacy-wot.conf`.
- Kopia konfiguracji nginx sprzed wdrożenia: `/root/wot-v2-deployment-backup-20261211T110816Z/`.
- Plik hasła panelu: `/etc/nginx/wot-drops-v2.htpasswd`, root:www-data, 640.
- Dane konta i ustawienia: `data/config`, poza Git.

## Wyniki sprawdzenia środowiska

- Budowa własnego obrazu zakończona powodzeniem; aplikacja czeka na sesję przez stronę.
- Testy callbacku: poprawny adres, niewłaściwy state/host/protokół, powtórzone parametry, brak tokenu, jednorazowe zużycie sesji i state Unicode.
- Nginx: poprawna konfiguracja, udane przeładowanie.
- HTTP 401 bez hasła dla strony, JS, API, panelu i WebSocket.
- HTTP 403 dla obcego Origin formularza i WebSocket.
- Odrzucony niepoprawny callback.
- HTTP 200 z uwierzytelnieniem dla strony i API.
- Playwright/Chromium: strona desktop i telefon, bez przewijania poziomego i błędów JS/HTTP; połączenie noVNC przez `wss://lemanczyk-it.pl/world-of-tanks-dropy/panel/websockify`, widoczny interfejs minera.
- Kontener zdrowy; obserwowane zużycie RAM około 84 MiB przed autoryzacją, limit 512 MiB.
- Porty 8768 i 8769 wyłącznie na 127.0.0.1; brak publikacji portu 5900.
- Główna witryna nadal zwraca HTTP 200.

**Status funkcjonalny:** środowisko gotowe, oczekuje na autoryzację właściciela konta. Nie potwierdzono jeszcze kampanii WoT, wzrostu postępu ani odbioru dropu.

## Wycofanie

Zatrzymaj tylko nową aplikację: `docker compose stop miner`. Usuń dodane include z obu serwerów HTTPS lub przywróć odpowiednie pliki z kopii (po porównaniu, czy od tego czasu nie doszły inne zmiany). Uruchom `nginx -t`, następnie przeładuj nginx. Dane sesji zachowaj prywatnie albo usuń dopiero po świadomej decyzji właściciela. Kod v1 zachowano w poprzednim repo.
