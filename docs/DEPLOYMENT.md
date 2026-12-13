# Wdrożenie

Push na `main` z zielonym workflow `Check` uruchamia workflow `Deploy` na self-hosted runnerze na VPS-ie. Runner wywołuje przez `sudo` wrapper `/usr/local/sbin/wot-drops-v2-deploy`. Wrapper wdraża commit w `/opt/wot-twitch-drops-dashboard-v2` za pomocą `deploy/deploy.py`. Ten sam mechanizm działa w repozytoriach ekosystemu Lemanczyk IT. Różnice wynikają z tego, że to repozytorium jest publiczne (sekcja „Granica bezpieczeństwa”).

Konfigurację VPS-a wykonuje się jednorazowo według sekcji „Jednorazowa konfiguracja VPS”. Dopóki nie ma runnera, workflow `Deploy` czeka w kolejce i nic nie wdraża.

## Przebieg wdrożenia

1. Wrapper odczytuje z checkoutu runnera wyłącznie SHA commita. Git działa przy tym na koncie runnera, nie roota.
2. Root pobiera `main` z `https://github.com/Divithy-IT/wot-twitch-drops-dashboard-v2.git` do `refs/remotes/origin/main` w `/opt` i wymaga, żeby commit był na `origin/main`.
3. Deployer jest wyciągany przez `git show <sha>:deploy/deploy.py` z repozytorium należącego do roota. Nic, co runner może zapisać, nie jest wykonywane jako root.
4. Kontrole wstępne (odmowa = `DEPLOY_REFUSED`, nic nie zmieniono):
   - `/opt/wot-twitch-drops-dashboard-v2` i jego `.git` należą do roota i nie są zapisywalne dla grupy ani innych,
   - `git status --porcelain` jest pusty (`data/` i `backups/` są ignorowane),
   - istnieje `data/config`,
   - wdrożony commit jest przodkiem nowego. Wdrożenie działa tylko do przodu.
   - istnieje kontener minera (pierwszy start wykonuje się ręcznie).
5. Aktualny obraz dostaje dodatkowy tag `wot-twitch-drops-dashboard-v2:previous`, a checkout przechodzi na nowy commit (`git merge --ff-only`).
6. `docker compose build miner`. Stary kontener działa dalej w trakcie budowania.
7. Jeżeli obraz się nie zmienił i `compose.yaml` jest bez zmian (np. zmiana dotyczy tylko dokumentacji), miner nie jest restartowany: `restart=not-needed`.
8. W przeciwnym razie: `docker compose stop miner`, kopia `data/config` do `backups/deploy/config-<UTC>-<poprzedni sha>.tar.gz` (prawa 0600, retencja 10 kopii), `docker compose up -d --no-build miner`.
9. Deployer odpytuje `http://127.0.0.1:8769/health` maksymalnie przez 300 s. Sukces oznacza odpowiedź `200`. Stan `awaiting_login` z `/api/state` jest akceptowany tylko wtedy, gdy miner czekał na logowanie Twitch już przed wdrożeniem. Utrata sesji przez nową wersję jest traktowana jako regresja.
10. Wynik: `DEPLOY_OK commit=… changed=… restart=performed|not-needed|not-performed health=…`.

Zatrzymany miner pozostaje zatrzymany. Deployer aktualizuje kod i obraz, ale go nie uruchamia (`restart=not-performed reason=miner-stopped`).

Deployer nie instaluje plików spoza kontenera. Plan wypisuje je jako `MANUAL`:

| Zmiana | Co zrobić ręcznie |
| --- | --- |
| `ops/*.service`, `ops/*.timer` | `sudo cp` do `/etc/systemd/system/`, `sudo systemctl daemon-reload` |
| `deploy/nginx/` | instalacja fragmentu, `sudo nginx -t`, `sudo systemctl reload nginx` |
| `deploy/bin/wot-drops-v2-deploy` | ponowna instalacja wrappera (`deploy/setup-vps.sh` albo krok 3 konfiguracji) |
| `deploy/sudoers/` | ponowna instalacja sudoers (`deploy/setup-vps.sh` albo krok 4 konfiguracji) |

Skrypty `ops/*.py` są uruchamiane przez systemd bezpośrednio z `/opt`, więc ich zmiany działają od razu po wdrożeniu.

## Automatyczny powrót

Każdy błąd po przejściu checkoutu na nowy commit kończy się `DEPLOY_FAILED stage=<etap>` i automatycznym powrotem:

- `git reset --keep <poprzedni commit>` w `/opt`,
- tag z `compose.yaml` wskazuje ponownie poprzedni obraz,
- jeśli kontener był już zatrzymany lub odtworzony: `docker compose up -d --no-build miner` i ponowne sprawdzenie `/health`.

Powrót niczego nie buduje, więc nie zależy od sieci ani cache Dockera. Błąd budowania (`stage=build`) nie dotyka działającego kontenera (`container=untouched`). Workflow kończy się błędem także po udanym powrocie. Jeśli powrót się nie uda, deployer wypisuje `ROLLBACK_FAILED` i trzeba wykonać kroki z sekcji „Ręczny powrót na VPS-ie”.

## Rollback

### Zalecany: revert na `main`

```bash
git revert <zły commit>
git push origin main
```

Po zielonym `Check` workflow `Deploy` wdraża poprawkę do przodu. To jedyny sposób, który utrzymuje `main` zgodny z produkcją.

### Ręczny powrót na VPS-ie

Gdy trzeba przywrócić poprzednią wersję od razu, bez czekania na CI:

```bash
cd /opt/wot-twitch-drops-dashboard-v2
git log --oneline -5
sudo git reset --keep <poprzedni commit>
sudo docker tag wot-twitch-drops-dashboard-v2:previous "$(sudo docker compose config --images)"
sudo docker compose up -d --no-build miner
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8769/health
```

Tag `:previous` wskazuje obraz sprzed ostatniego wdrożenia. Po ręcznym powrocie wykonaj także revert na `main`. W przeciwnym razie następny push wdroży ponownie zły kod, bo przejście do przodu z cofniętego commita jest dozwolone.

### Przywrócenie `data/config` z kopii

Kopia zawiera sesję Twitch (`cookies.jar`) i ustawienia. Przechowuj ją prywatnie.

```bash
cd /opt/wot-twitch-drops-dashboard-v2
sudo ls -1 backups/deploy/
sudo docker compose stop miner
sudo mv data/config "data/config.broken-$(date -u +%Y%m%dT%H%M%SZ)"
sudo tar -xzf backups/deploy/config-<UTC>-<sha>.tar.gz -C data
sudo ls -ln data/config
sudo docker compose up -d --no-build miner
```

`tar` uruchomiony jako root zachowuje właściciela UID/GID 1000. Ręczne kopie z `scripts/backup.sh` znajdują się w `backups/wot-v2-*.tar.gz` i obejmują również kod. Retencja deployera ich nie usuwa.

## Jednorazowa konfiguracja VPS

Całą konfigurację (kroki 1–6) wykonuje jedno polecenie uruchomione **jako root** na VPS-ie (np. po `sudo -i`):

```bash
cd /opt/wot-twitch-drops-dashboard-v2 && git fetch --no-tags https://github.com/Divithy-IT/wot-twitch-drops-dashboard-v2.git +refs/heads/main:refs/remotes/origin/main && git show refs/remotes/origin/main:deploy/setup-vps.sh | bash
```

Skrypt `deploy/setup-vps.sh`:

- sprawdza ustawienie z kroku 0 przez `gh` na koncie `mlemanczyk` i tylko ostrzega, jeśli jest inne,
- zatrzymuje się na pierwszym błędzie z komunikatem `BŁĄD (<krok>)` i wskazówką `Co zrobić`,
- jest idempotentny: istniejące konto, zarejestrowany runner, zainstalowana i działająca usługa oraz aktualny wrapper i sudoers są pomijane,
- token rejestracyjny pobiera przez `gh api` na koncie `mlemanczyk`. Jeśli to się nie uda, prosi o wpisanie tokenu z terminala. Tokena nie wypisuje ani nie zapisuje,
- pobiera runner v2.339.0 i sprawdza jego sumę SHA-256,
- instaluje wrapper i sudoers z `origin/main` (sudoers po `visudo -cf`), zanim runner zacznie przyjmować joby,
- kończy planem wdrożenia (`PLAN_OK`) i podsumowaniem `SETUP_OK`. **Nie uruchamia wdrożenia** (krok 7).

Przy sukcesie ostatnie linie wyglądają tak:

```text
== Podsumowanie
  ZROBIONO   konto github-runner-wot z katalogiem /opt/actions-runner-wot-drops
  …
  PLAN_OK changed=<liczba> manual=<liczba>

SETUP_OK - konfiguracja VPS zakończona. Wdrożenie NIE zostało uruchomione.
```

Poniższe kroki ręczne opisują to samo i służą jako zapas, gdy skrypt nie może zostać użyty. Polecenia wykonuje się na VPS-ie z konta z `sudo`. Kolejność ma znaczenie: wrapper i sudoers muszą istnieć, zanim runner zacznie przyjmować joby.

**Zanim zaczniesz:** ten kod musi być już na `main`, bo krok 6 pobiera deployer z `origin/main`. Po pierwszym pushu workflow `Deploy` zakolejkuje się i będzie czekał na runnera. Anuluj go w zakładce Actions i uruchom ponownie w kroku 7.

### 0. Ustawienia GitHuba

Repozytorium jest publiczne. Workflow z PR-a z forka mógłby wskazać `runs-on: self-hosted` i uruchomić obcy kod na VPS-ie. Przed rejestracją runnera ustaw:

**GitHub → Divithy-IT/wot-twitch-drops-dashboard-v2 → Settings → Actions → General → Approval for running fork pull request workflows from contributors → Require approval for all external contributors.**

Następnie wygeneruj token rejestracyjny (ważny godzinę): **Settings → Actions → Runners → New self-hosted runner → Linux x64**. Ten ekran podaje również aktualny adres archiwum runnera i jego sumę kontrolną. Tokena nie zapisuj w repozytorium ani w notatkach.

### 1. Kontrola checkoutu w `/opt`

```bash
cd /opt/wot-twitch-drops-dashboard-v2
stat -c '%U %a %n' . .git
sudo git status --porcelain
sudo git fetch --no-tags https://github.com/Divithy-IT/wot-twitch-drops-dashboard-v2.git +refs/heads/main:refs/remotes/origin/main
sudo git merge-base --is-ancestor HEAD refs/remotes/origin/main && echo HEAD-na-origin-main
```

Oczekiwane wyniki: właściciel `root` w obu wierszach, prawa bez zapisu dla grupy i innych (np. `755`), pusty `status` i komunikat `HEAD-na-origin-main`. Jeśli `/opt` był aktualizowany z repozytorium roboczego w `/root` i ma commity spoza GitHuba, deployer odmówi wdrożenia. Najpierw doprowadź `/opt` do commita z `origin/main` tą samą procedurą co dotąd (`./scripts/backup.sh`, potem przejście na commit z GitHuba).

### 2. Konto runnera

Ten runner ma osobne konto `github-runner-wot`, a nie wspólne `github-runner` używane przez repozytoria ekosystemu. Kod z tego publicznego repozytorium nie ma dostępu do katalogów pozostałych runnerów.

```bash
sudo useradd --system --create-home --home-dir /opt/actions-runner-wot-drops --shell /bin/bash github-runner-wot
sudo chown github-runner-wot:github-runner-wot /opt/actions-runner-wot-drops
sudo chmod 750 /opt/actions-runner-wot-drops
id github-runner-wot
```

Konto nie może należeć do grup `sudo` ani `docker`. Członkostwo w grupie `docker` daje uprawnienia roota. Jedyne uprawnienie roota nadaje plik sudoers z kroku 4.

### 3. Wrapper

```bash
cd /opt/wot-twitch-drops-dashboard-v2
sudo git show refs/remotes/origin/main:deploy/bin/wot-drops-v2-deploy | sudo install -m 0755 -o root -g root /dev/stdin /usr/local/sbin/wot-drops-v2-deploy
sudo head -20 /usr/local/sbin/wot-drops-v2-deploy
```

Wrapper ma stałe ścieżki i nie przyjmuje innych argumentów niż `--plan`. Jego zmiany w repozytorium wymagają ponownego wykonania tego kroku. Plan wdrożenia oznacza je jako `MANUAL`.

### 4. Sudoers

```bash
cd /opt/wot-twitch-drops-dashboard-v2
sudo git show refs/remotes/origin/main:deploy/sudoers/54-wot-drops-v2-deploy | sudo tee /root/54-wot-drops-v2-deploy >/dev/null
sudo visudo -cf /root/54-wot-drops-v2-deploy
sudo install -m 0440 -o root -g root /root/54-wot-drops-v2-deploy /etc/sudoers.d/54-wot-drops-v2-deploy
sudo rm /root/54-wot-drops-v2-deploy
sudo visudo -c
sudo -u github-runner-wot sudo -n -l
```

Ostatnie polecenie powinno pokazać dokładnie dwa wpisy: `wot-drops-v2-deploy ""` i `wot-drops-v2-deploy --plan`.

### 5. Instalacja runnera

```bash
sudo -u github-runner-wot bash
cd /opt/actions-runner-wot-drops
curl -o actions-runner.tar.gz -L <ADRES Z EKRANU GITHUBA>
echo "<SUMA Z EKRANU GITHUBA>  actions-runner.tar.gz" | sha256sum -c
tar xzf actions-runner.tar.gz
./config.sh \
  --url https://github.com/Divithy-IT/wot-twitch-drops-dashboard-v2 \
  --token <TOKEN Z KROKU 0> \
  --name lemanczyk-vps \
  --labels lemanczyk-vps \
  --work _work \
  --unattended --replace
exit
```

Usługa (zależności systemowe są już zainstalowane przez runnery ekosystemu):

```bash
cd /opt/actions-runner-wot-drops
sudo ./svc.sh install github-runner-wot
sudo ./svc.sh start
sudo ./svc.sh status
```

Runner powinien pojawić się jako **Idle** w Settings → Actions → Runners.

### 6. Plan przed pierwszym automatem

Checkout runnera powstanie dopiero przy pierwszym jobie, dlatego pierwszy plan uruchamia się bezpośrednio:

```bash
cd /opt/wot-twitch-drops-dashboard-v2
sudo sh -c 'git show refs/remotes/origin/main:deploy/deploy.py > /run/wot-drops-v2-deploy-plan.py'
sudo python3 -I /run/wot-drops-v2-deploy-plan.py --target refs/remotes/origin/main
sudo rm /run/wot-drops-v2-deploy-plan.py
```

Sprawdź: `current` to commit działający dziś na produkcji, linie `CHANGE` obejmują zmiany od tego commita, a `PLAN_OK` kończy wydruk. Linie `MANUAL` dla `deploy/bin/` i `deploy/sudoers/` są przy pierwszym uruchomieniu spodziewane, bo kroki 3–4 zostały już wykonane.

### 7. Pierwszy przebieg automatu

**Actions → Deploy → Run workflow → Branch: main.**

Job tworzy checkout runnera i wywołuje wrapper przez `sudo`. Jeśli od działającego commita zmieniły się tylko CD, testy i dokumentacja, oczekiwany wynik to `DEPLOY_OK … restart=not-needed`. Od tego momentu każdy push na `main` z zielonym `Check` wdraża się sam.

## Weryfikacja po wdrożeniu

```bash
cd /opt/wot-twitch-drops-dashboard-v2
git log --oneline -1
sudo docker compose ps
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8769/health
curl -s http://127.0.0.1:8769/api/runtime
sudo ls -1 backups/deploy/
```

`/health` z kodem `200` oznacza świeży odczyt ekwipunku. Naliczanie minut potwierdza dopiero `progress` w `/api/runtime` lub `scripts/check-twitch-inventory.py` (README, „Weryfikacja naliczania”).

## Granica bezpieczeństwa

- Root nie uruchamia gita ani żadnego pliku z katalogu runnera. Z checkoutu runnera wrapper pobiera wyłącznie SHA. Kod pochodzi z GitHuba, a deployer z repozytorium należącego do roota.
- Wdrożyć można wyłącznie commit z `origin/main`, tylko do przodu, z czystego `/opt`.
- **Kto może wypchnąć commit na `main`, ten może zmienić produkcję.** Tak działa każdy model push-to-deploy.
- Runner na publicznym repozytorium wykonuje kod jobów jako `github-runner-wot`. Ustawienie z kroku 0 wymaga zatwierdzenia workflow z forków przed uruchomieniem. Nie zatwierdzaj PR-ów z forków, które zmieniają `.github/workflows/`.
- Konto runnera nie ma dostępu do Dockera ani do `data/`. `data/` i `backups/` mają prawa 700.

## Współpraca z watchdogiem

`wot-miner-watchdog.timer` restartuje tylko działający kontener w stanie `unhealthy`, nie częściej niż raz na 10 minut. W czasie wdrożenia kontener ma stan `starting` przez `start_period` (60 s). Ewentualny restart przez watchdog w trakcie sprawdzania zdrowia nie przerywa wdrożenia, bo deployer odpytuje `/health` do 300 s.

Każde wdrożenie ze zmianą obrazu zostawia poprzedni obraz pod tagiem `:previous`, a starsze stają się obrazami bez tagu. Miejsce zwalnia `sudo docker image prune` po sprawdzeniu, że nie usunie obrazów innych projektów.

## Diagnostyka

| Objaw | Przyczyna |
| --- | --- |
| Job czeka w kolejce | usługa runnera nie działa: `sudo ./svc.sh status` w `/opt/actions-runner-wot-drops` |
| `sudo: a password is required` | brak lub zły `/etc/sudoers.d/54-wot-drops-v2-deploy` albo inna ścieżka wrappera |
| `checkout runnera … nalezy do …` | runner zarejestrowany na innym koncie lub z innym `--work` |
| `nie znajduje sie na origin/main` | job uruchomiony z gałęzi innej niż `main` |
| `checkout w /opt ma lokalne zmiany` | ktoś edytował pliki w `/opt`; ustal co, zanim cokolwiek usuniesz |
| `nie jest przodkiem` | `/opt` ma commit spoza `main` albo `main` został przepisany |
| `trwa inne wdrozenie` | równoległe ręczne wdrożenie; powtórz po jego zakończeniu |
| `DEPLOY_FAILED stage=build` | błąd `docker compose build`; produkcja działa bez zmian |
| `DEPLOY_FAILED stage=health` | nowa wersja nie wstała; `sudo docker compose logs --tail=80 miner` |

## Ręczne wdrożenie bez runnera

Z checkoutu w `/opt`, z tymi samymi kontrolami co automat:

```bash
cd /opt/wot-twitch-drops-dashboard-v2
sudo git fetch --no-tags https://github.com/Divithy-IT/wot-twitch-drops-dashboard-v2.git +refs/heads/main:refs/remotes/origin/main
sudo sh -c 'git show refs/remotes/origin/main:deploy/deploy.py > /run/wot-drops-v2-deploy-manual.py'
sudo python3 -I /run/wot-drops-v2-deploy-manual.py --target refs/remotes/origin/main
sudo python3 -I /run/wot-drops-v2-deploy-manual.py --target refs/remotes/origin/main --apply
sudo rm /run/wot-drops-v2-deploy-manual.py
```

## Historia: wdrożenie 12 grudnia 2026

Repo robocze znajduje się w `/root/wot-twitch-drops-dashboard-v2`, a wdrożenie w `/opt/wot-twitch-drops-dashboard-v2`. Projekt Compose ma nazwę `wot-drops-v2`. Kontener `wot-drops-v2-miner-1` działa z priorytetem WorldofTanks (182560660), następnie Dakillzor (25722719), cyganzor (62603776), KamilEater (123584344) i pozostałe kanały z aktywną kampanią WoT (zmiana z 13 grudnia 2026).

Stan i postęp są dostępne przez `/world-of-tanks-dropy/api/runtime` po uwierzytelnieniu. `/health` backendu zwraca 503 przy niedokończonym starcie, nieaktualnym heartbeat lub braku wzrostu przez pięć minut przy aktywnym oglądaniu. Docker sprawdza także HTTP interfejsu noVNC. Systemd timer `wot-miner-watchdog.timer` może zrestartować unhealthy kontener raz na dziesięć minut.

Sesja i ustawienia pozostają w `data/config`, poza Git. Kopię sprzed naprawy zachowano prywatnie w `/root/wot-repair-20261212/config-before.tar.gz`. Historię kodu zachowano również w before.bundle. Potwierdzenia serwerowych odczytów i diagnozy pozostają w tym samym prywatnym katalogu. Zawartości plików sesji i pełnych logów nie publikuj.

Czynności naprawcze obejmowały przywrócenie działania aplikacji po awarii X11, ograniczenie przetwarzania ekwipunku do WoT, obsługę pełnej playlisty oraz testy przełączeń. Testy na zasymulowanych zdarzeniach backendu nie zastępują obserwacji następnego rzeczywistego startu oficjalnego kanału. Minuty z bieżącej transmisji Dakillzora sprawdzono niezależnym odczytem Twitch Inventory.

## English

A push to `main` that passes the `Check` workflow triggers `Deploy` on a self-hosted runner (label `lemanczyk-vps`, dedicated account `github-runner-wot`). The runner calls `sudo /usr/local/sbin/wot-drops-v2-deploy`. The root wrapper reads only the commit SHA from the runner's checkout. It fetches `main` from GitHub into the root-owned `/opt/wot-twitch-drops-dashboard-v2`, requires the commit to be on `origin/main`, and runs `deploy/deploy.py` taken from that commit. The deployer fast-forwards the checkout and builds the image while the old container keeps running. It then stops the miner, backs up `data/config` to `backups/deploy/`, starts the new container and waits up to 300 s for `http://127.0.0.1:8769/health`. On any failure it resets the checkout, re-tags the previous image and starts it again without rebuilding. Preferred rollback is `git revert` on `main`. The emergency path uses the `:previous` image tag. One-time VPS setup (runner, wrapper, sudoers, fork-PR approval check) is done by `deploy/setup-vps.sh`, piped from `origin/main` into `bash` as root; it is idempotent, ends with a deployment plan and does not deploy. The manual steps above remain as a fallback.
