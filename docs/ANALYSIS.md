# Analiza — 2026-12-11

## Poprzednia próba

Archiwum v1 (`docs/archive/TWITCH_BROWSER_ARCHIVE.md`) opisuje odrzucanie logowania przeglądarki VPS: HTTP 400, `error_code: 5025`, komunikat o nieobsługiwanej przeglądarce. Problem występował w Firefoxie i Chromium. Sam OAuth v1 i publiczny Twitch Helix API nie zapewniały widzowi automatycznego naliczania i odbierania dropów.

## Projekt z linku

https://twitchdropsminer.com/ wskazuje fork https://github.com/Davixk/TwitchDropsMiner i obrazy `nokodo/twitchdropsminer`. Wbrew skrótowemu opisowi „headless” kontener ma aplikację Tk oraz noVNC na porcie 5800. Nie wymaga fizycznego monitora. Silnik nie pobiera pełnego obrazu i dźwięku transmisji; korzysta z niepublicznych mechanizmów Twitcha. Zmiany po stronie Twitcha mogą przerwać jego działanie.

## Test na tym VPS

- `latest`: zbudowany 2025-12-13, digest `sha256:fbacf3ab15fe8a7a2f301d3de93566dbb38d8861914e44a87de30eeb50af9ee8`.
- `dev`: zbudowany 2026-10-02, commit `e0517104cecefd6c89b8fbbdfb56362a515517a9`, digest `sha256:8aeabc094e55be225fe2be1551083423505844b07060bfba9abce380ff52cdb4`.
- Sprawdzono Dockerfile, startapp.sh, settings.py, serializację ustawień oraz przepływ autoryzacji.
- Uruchomiony `dev` miał sprawny noVNC, ale silnik zatrzymał się na `KeyError: device_code`.
- Oddzielne zapytanie do Twitch `/oauth2/device` dla używanego klienta Android zwróciło **400 invalid client**. To błąd aktualnego sposobu autoryzacji, występujący przed logowaniem użytkownika.
- [#20 forka](https://github.com/Davixk/TwitchDropsMiner/issues/20) opisuje historyczne problemy z aktualizacją obrazu; sam wybór nowszego `dev` nie rozwiązał nowej autoryzacji.

## Rozwiązanie v2

Własny niewielki launcher uruchamia zachowany kod źródłowy silnika. W czasie wykonania zastępuje `_AuthState._oauth_login` przekazaniem sesji z lokalnej przeglądarki. Po powrocie ze standardowej walidacji sesji aktualizuje status strony. Lokalna konfiguracja silnika ogranicza listę obserwowanych kanałów do WorldofTanks. Nie dodano przeglądarki ani automatycznego wpisywania hasła na VPS.

Używany jest oficjalny endpoint `https://id.twitch.tv/oauth2/authorize`, dotychczasowy klient Android i zarejestrowany adres powrotny `https://www.twitch.tv/`. Właściciel konta loguje się na Twitch we własnej przeglądarce, zatwierdza dostęp i przekazuje adres powrotny przez prywatny formularz HTTPS. Jest to mechanizm implicit grant opisany w [PR #1205](https://github.com/DevilXD/TwitchDropsMiner/pull/1205), a nie zmiana mechanizmu naliczania nagród. PR został zamknięty; upstream wybrał integrację przeglądarki. Nasze rozwiązanie jest osobną, lokalnie utrzymywaną adaptacją dla tego VPS.

Nie wybrano wariantu SMARTBOX, ponieważ [PR #1180](https://github.com/DevilXD/TwitchDropsMiner/pull/1180) wskazuje brak pełnej listy kampanii dla tego klienta i konieczność zewnętrznego katalogu kampanii. Wybrany wariant zachowuje dotychczasowy klient silnika i nie dodaje zewnętrznego katalogu ani odbiorcy tokenów.

## Kryterium powodzenia

Działający HTTPS/noVNC i stan `awaiting_login` potwierdzają gotowe środowisko. Pełne powodzenie wymaga autoryzacji konta przez właściciela, pobrania kampanii WoT, wyboru kwalifikującego się kanału i potwierdzenia wzrostu postępu. Odebranie pierwszego dropu potwierdzi ostatni etap, kiedy kampania i czas oglądania na to pozwolą.

Jeżeli autoryzacja działa, lecz odczyt kampanii lub postęp nie działa, kolejnym krokiem jest diagnoza odpowiedzi silnika, nie ponawianie logowania hasłem na VPS. Nie uznajemy samego kodu HTTP 200 lub stanu kontenera healthy za dowód farmienia.
