# World of Tanks Twitch Drops v2

Miner działa na VPS-ie po zamknięciu strony. Zawsze najpierw wybiera oficjalny kanał **WorldofTanks**, gdy ten jest na żywo i może naliczać aktywny drop WoT dla połączonego konta. W pozostałym czasie wybiera kolejno **Dakillzora**, **cyganzora** i **KamilEatera**, a gdy żaden z nich się nie kwalifikuje, dowolny inny kanał WoT, na którym aktywna kampania może naliczać minuty (kanały wskazane przez kampanię, np. „Santa's Helpers”, oraz transmisje z włączonymi dropami, maksymalnie 20 naraz, według liczby widzów). Kanał wyższego priorytetu przejmuje oglądanie natychmiast po wejściu na żywo. Gdy nic się nie kwalifikuje, miner czeka. Lista i kolejność są w `app/channel_policy.py`.

Panel i stan procesu są dostępne pod https://lemanczyk-it.pl/world-of-tanks-dropy/. Dostęp wymaga osobnego hasła HTTP Basic. Sesja Twitch jest zachowywana w prywatnym katalogu danych.

## Weryfikacja naliczania

Strona pokazuje wybrany kanał oraz odczyt minut z ekwipunku Twitcha. Endpoint `api/runtime` zawiera czas ostatniego odczytu, kwalifikację obu kanałów i stan obsługi streamu. W polu `progress` są wyłącznie minuty potwierdzone przez Twitch. Skrypt pozwala sprawdzić je niezależnie od interfejsu minera.

```bash
docker exec -i wot-drops-v2-miner-1 /opt/miner-env/bin/python - < scripts/check-twitch-inventory.py
docker compose logs --tail=80 miner
docker compose ps
```

Wybór nadawcy reaguje na zdarzenia startu, końca i aktualizacji transmisji. Dodatkowy odczyt stanu odbywa się co około 15 sekund, a lista kampanii jest odświeżana co minutę. Kryterium pierwszeństwa obejmuje konto połączone z grą, aktywność kampanii, pozostałe nagrody oraz kwalifikację nadawcy. Kanał musi nadawać w kategorii World of Tanks, bo tylko wtedy Twitch nalicza minuty. Kanał wskazany przez kampanię nie potrzebuje dodatkowo ogólnego znacznika dropów.

## Źródła i lokalne zmiany

Punktem wyjścia jest [Davixk/TwitchDropsMiner](https://github.com/Davixk/TwitchDropsMiner), wskazywany przez [twitchdropsminer.com](https://twitchdropsminer.com/), commit `e0517104cecefd6c89b8fbbdfb56362a515517a9`. Zachowano silnik i interfejs Tk/noVNC. Projekt bazuje na [DevilXD/TwitchDropsMiner](https://github.com/DevilXD/TwitchDropsMiner). Obsługę playlisty porównano również z aktualnymi wersjami [fireph](https://github.com/fireph/TwitchDropsMiner) i [rangermix](https://github.com/rangermix/TwitchDropsMiner), na licencji MIT.

Lokalne zmiany obejmują autoryzację w przeglądarce właściciela, priorytet dwóch kanałów, odczyt wszystkich nowych fragmentów playlisty, zachowanie sesji odtwarzania podczas odświeżania metadanych i kontrolę rzeczywistego postępu. Ekwipunek jest ograniczony do WoT, aby ograniczyć zużycie pamięci i zasobów graficznych. Usunięto szacunkowe dopisywanie minut.

## Logowanie

1. Otwórz stronę i podaj hasło panelu.
2. Wybierz „Zaloguj przez Twitch” i zatwierdź dostęp na oficjalnej stronie Twitcha we własnej przeglądarce.
3. Wklej cały adres powrotny `https://www.twitch.tv/#access_token=…` do chronionego formularza.
4. Sprawdź stan połączenia i postęp w aktywnej kampanii.

Adres powrotny zawiera dane sesji. Zachowuj go prywatnie, podobnie jak `data/config/cookies.jar`. Formularz weryfikuje jednorazowy parametr state, adres powrotny i klienta OAuth. Konto Twitch musi być połączone z właściwym kontem Wargaming.

## Uruchomienie

```bash
sudo ./scripts/init.sh
docker compose up -d --build
docker compose ps
```

Nginx korzysta z fragmentów `deploy/nginx/`. Porty 8768 i 8769 nasłuchują na localhost. Plik `/etc/nginx/wot-drops-v2.htpasswd` ma prawa 640 i grupę www-data. Inicjalizacja kontenera uruchamia aplikację jako UID/GID 1000. Ustawienia startowe włączają wyłącznie WoT oraz sprawdzanie dostępności dropów na kanale.

## Kontrola działania i odzyskiwanie

Healthcheck obejmuje świeżość działania backendu i odczytu ekwipunku. Po pięciu minutach bez wzrostu przy wybranym kanale stan zmienia się na `stalled`, a HTTP health zwraca 503. Proces oczekujący na transmisję z aktualnym ekwipunkiem pozostaje zdrowy.

Jednostki `ops/wot-miner-watchdog.*` sprawdzają zdrowie kontenera co minutę. Przy stanie unhealthy mogą zrestartować cały kontener, co usuwa również uszkodzony stan serwera graficznego. Restart jest ograniczony do jednego na dziesięć minut. Wyłączony kontener pozostaje wyłączony. Oczekiwanie na ręczne logowanie Twitch wstrzymuje restart.

```bash
sudo cp ops/wot-miner-watchdog.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now wot-miner-watchdog.timer
journalctl -u wot-miner-watchdog.service
sudo ./scripts/backup.sh
```

Kopia zawiera sesję i musi pozostać prywatna. Push na `main` z zielonym `Check` wdraża się automatycznie. Przed odtworzeniem kontenera zapisywana jest kopia `data/config`, a przy niepowodzeniu przywracany jest poprzedni commit i obraz. Konfiguracja, rollback i ręczne wdrożenie są opisane w `docs/DEPLOYMENT.md`. Obraz bazowy oraz zależności są przypięte. Baza Alpine 3.18 i istniejące wersje bibliotek pozostają długiem technicznym opisanym w prywatnym audycie. Integracja zależy od zachowania Twitcha i ważności sesji.

## Testy

```bash
python3 -m unittest discover -s tests -v
docker exec -i wot-drops-v2-miner-1 /opt/miner-env/bin/python - < tests/backend_checks.py
```

CI sprawdza regułę pierwszeństwa, obsługę logowania, świeżość healthchecka, ograniczenia restartów oraz backend w zbudowanym obrazie. Testy backendu obejmują start i koniec oficjalnej transmisji, pomijanie duplikatów segmentów, przerwanie obsługi po przełączeniu oraz zachowanie sesji tego samego broadcastu.
