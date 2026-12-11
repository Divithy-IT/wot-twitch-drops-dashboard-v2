# WoT Twitch Drops Dashboard v2

Wersja v2 projektu [wot-twitch-drops-dashboard](https://github.com/Divithy-IT/wot-twitch-drops-dashboard). Twitch Drops Miner na VPS, z priorytetem wyłącznie dla **World of Tanks**.

**Strona i logowanie:** https://lemanczyk-it.pl/world-of-tanks-dropy/

**Panel minera:** https://lemanczyk-it.pl/world-of-tanks-dropy/panel/

Stary adres `https://gry.lemanczyk-it.pl/wot/` przekierowuje na nową stronę.

Silnik pochodzi z [Davixk/TwitchDropsMiner](https://github.com/Davixk/TwitchDropsMiner), wskazywanego przez [twitchdropsminer.com](https://twitchdropsminer.com/), na bazie [DevilXD/TwitchDropsMiner](https://github.com/DevilXD/TwitchDropsMiner). Kod źródłowy zachowano w `vendor/twitchdropsminer/` wraz z licencją MIT, bez zmian. Commit: `e0517104cecefd6c89b8fbbdfb56362a515517a9`. Nasz kod w `app/` dodaje polską stronę i zastępuje wycofane logowanie kodem urządzenia autoryzacją OAuth w lokalnej przeglądarce.

## Połączenie konta Twitch

1. Otwórz stronę i podaj osobne dane dostępu do panelu. To **nie jest hasło Twitcha**.
2. Kliknij **Zaloguj przez Twitch**. Logowanie i zatwierdzenie dostępu odbywa się na oficjalnej stronie Twitcha, w przeglądarce Twojego komputera lub telefonu.
3. Po przekierowaniu na Twitch skopiuj cały adres z paska przeglądarki, zaczynający się od `https://www.twitch.tv/#access_token=…`.
4. Wklej adres w chronionym formularzu na swojej domenie i kliknij **Połącz konto**. Nie wysyłaj adresu ani tokenu na czat i nie udostępniaj zrzutów paska adresu.
5. Otwórz panel minera. Sprawdź kampanie **World of Tanks**, kwalifikujący się kanał i wzrost postępu.
6. Konto Twitch musi być połączone z właściwym kontem Wargaming. Sprawdź [kampanie](https://www.twitch.tv/drops/campaigns) i [ekwipunek](https://www.twitch.tv/drops/inventory).

Formularz sprawdza adres powrotny, jednorazowy parametr `state`, ważność sesji i zgodność identyfikatora klienta w Twitch OAuth `/validate`. Token trafia do minera w pamięci, następnie standardowy kod minera zapisuje sesję w `data/config/cookies.jar`. Formularz nie zapisuje tokenu w logach, adresach HTTP, localStorage ani osobnym pliku. Zwykłe cookies Twojej przeglądarki nie są importowane.

Próba logowania jest związana z uruchomieniem aplikacji. Jeśli kontener został zrestartowany podczas logowania, odśwież stronę i ponownie użyj jej przycisku Twitch.

## Uruchomienie na VPS

Wymagania: Linux, Docker Compose v2, nginx i certyfikat HTTPS.

```bash
git clone https://github.com/Divithy-IT/wot-twitch-drops-dashboard-v2.git
cd wot-twitch-drops-dashboard-v2
sudo ./scripts/init.sh
docker compose up -d --build
docker compose ps
curl -f http://127.0.0.1:8768/ >/dev/null
curl -f http://127.0.0.1:8769/health
```

Skrypt kopiuje ustawienia tylko przy pierwszym uruchomieniu. Priorytet `World of Tanks` i `PriorityMode=0` oznacza wyłącznie gry z listy priorytetów. Nie nadpisuje istniejącej sesji ani ustawień.

Obraz bazowy jest przypięty do digestu w `Dockerfile`, kod silnika jest zapisany w repo, a zależności Pythona w `requirements.lock`. Plik `requirements.txt` opisuje zależności bezpośrednie. Inicjalizacja kontenera działa jako root, aplikacja jako UID/GID 1000; nie ustawiaj `user:` w Compose, bo inicjalizacja obrazu tego nie obsługuje.

## Domena

Utwórz plik hasła HTTP Basic, np. `sudo htpasswd -c /etc/nginx/wot-drops-v2.htpasswd wotv2` (pakiet `apache2-utils`). Ustaw grupę `www-data` i prawa `640`. Hasła nie dodawaj do repo.

Skopiuj fragmenty z `deploy/nginx/` do `/etc/nginx/snippets/`. Dodaj `include /etc/nginx/snippets/world-of-tanks-dropy.conf;` do serwera HTTPS `lemanczyk-it.pl` i `include /etc/nginx/snippets/legacy-wot.conf;` do serwera HTTPS `gry.lemanczyk-it.pl`. Zastąp wcześniejsze location `/wot`, jeżeli istnieją. Następnie `sudo nginx -t && sudo systemctl reload nginx`.

Porty 8768 (noVNC) i 8769 (strona logowania) są przypięte wyłącznie do `127.0.0.1`; VNC 5900 nie jest publikowane. Nginx chroni wszystkie zasoby i WebSocket tym samym hasłem. POST logowania sprawdza Origin oraz niestandardowy nagłówek; WebSocket odrzuca obcy Origin. Dane dostępowe i cookies głównej strony nie są przekazywane do aplikacji.

## Utrzymanie

```bash
docker compose ps
docker compose logs --tail=80 miner
docker compose stats --no-stream
sudo ./scripts/backup.sh
docker compose stop miner
docker compose start miner
```

Healthcheck potwierdza HTTP/noVNC i proces aplikacji obsługujący stronę logowania. Nie potwierdza naliczania nagród. Samo połączenie konta też tego nie potwierdza — potrzebne są kampania WoT, kwalifikujący się kanał i wzrost postępu.

Backup zatrzymuje aplikację na czas archiwizacji i ponownie ją uruchamia. Zawiera dane sesji; przechowuj go prywatnie, poza Git. Aby przywrócić: zatrzymaj kontener, rozpakuj backup w katalogu wdrożenia i wykonaj `docker compose up -d --build`.

Aktualizacja: wykonaj backup, zapisz poprzedni commit, przejrzyj zmiany silnika i logowania, zmień źródła/digest/zależności, wykonaj `docker compose up -d --build`, sprawdź sesję, kampanie i postęp. Powrót: przywróć poprzedni commit i — jeżeli format danych się zmienił — backup.

## Weryfikacja

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q app vendor/twitchdropsminer
bash -n scripts/init.sh scripts/backup.sh
```

[Analiza i ograniczenia](docs/ANALYSIS.md) · [Wdrożenie i status](docs/DEPLOYMENT.md)

## Transmisja z priorytetem oficjalnego kanału

Przycisk „Oglądaj transmisję WoT” otwiera widok `/world-of-tanks-dropy/kanal/`. Otwarta strona pokazuje transmisję WorldofTanks, a podczas przerwy oficjalnego kanału wybiera Dakillzora, jeśli gra w World of Tanks. Na małych ekranach wyświetla link do wybranego kanału. Wybór dotyczy odtwarzacza na stronie. Miner na VPS zachowuje własny wybór kanału.

Na VPS jednostki z katalogu `ops/` sprawdzają oba kanały co około 30 sekund przez Twitch Helix. Jednostka używa systemowego użytkownika `wot-channel-status` i pliku `/etc/wot-channel-status.env` z wartościami `TWITCH_CLIENT_ID` i `TWITCH_CLIENT_SECRET` własnej aplikacji Twitch. Nginx udostępnia wyłącznie wynik w `status.json`.
