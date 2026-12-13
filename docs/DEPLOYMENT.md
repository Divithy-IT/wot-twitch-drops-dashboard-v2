# Wdrożenie 12 grudnia 2026

Repo robocze znajduje się w `/root/wot-twitch-drops-dashboard-v2`, a wdrożenie w `/opt/wot-twitch-drops-dashboard-v2`. Projekt Compose ma nazwę `wot-drops-v2`. Kontener `wot-drops-v2-miner-1` działa z priorytetem WorldofTanks (182560660), następnie Dakillzor (25722719), cyganzor (62603776), KamilEater (123584344) i pozostałe kanały z aktywną kampanią WoT (zmiana z 13 grudnia 2026).

Stan i postęp są dostępne przez `/world-of-tanks-dropy/api/runtime` po uwierzytelnieniu. `/health` backendu zwraca 503 przy niedokończonym starcie, nieaktualnym heartbeat lub braku wzrostu przez pięć minut przy aktywnym oglądaniu. Docker sprawdza także HTTP interfejsu noVNC. Systemd timer `wot-miner-watchdog.timer` może zrestartować unhealthy kontener raz na dziesięć minut.

Sesja i ustawienia pozostają w `data/config`, poza Git. Kopię sprzed naprawy zachowano prywatnie w `/root/wot-repair-20261212/config-before.tar.gz`. Historię kodu zachowano również w before.bundle. Potwierdzenia serwerowych odczytów i diagnozy pozostają w tym samym prywatnym katalogu. Zawartości plików sesji i pełnych logów nie publikuj.

Czynności naprawcze obejmowały przywrócenie działania aplikacji po awarii X11, ograniczenie przetwarzania ekwipunku do WoT, obsługę pełnej playlisty oraz testy przełączeń. Testy na zasymulowanych zdarzeniach backendu nie zastępują obserwacji następnego rzeczywistego startu oficjalnego kanału. Minuty z bieżącej transmisji Dakillzora sprawdzono niezależnym odczytem Twitch Inventory.
