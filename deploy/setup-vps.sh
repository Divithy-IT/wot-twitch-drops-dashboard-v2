#!/bin/bash
# Jednorazowa konfiguracja VPS dla automatycznego wdrażania WoT Drops v2.
# Wykonuje kroki 1-6 z docs/DEPLOYMENT.md. Kroku 7 (pierwszy Deploy) NIE uruchamia.
#
# Uruchomienie jako root na VPS:
#   cd /opt/wot-twitch-drops-dashboard-v2 && git fetch --no-tags https://github.com/Divithy-IT/wot-twitch-drops-dashboard-v2.git +refs/heads/main:refs/remotes/origin/main && git show refs/remotes/origin/main:deploy/setup-vps.sh | bash
#
# Skrypt jest idempotentny: ponowne uruchomienie pomija to, co już zrobione.
#
# Bash czyta ten skrypt ze stdin. Dlatego cała logika jest w funkcji main
# wywołanej w ostatniej linii (skrypt jest wczytany w całości, zanim cokolwiek
# się wykona), stdin jest potem przełączane na /dev/null, a jedyne pytanie
# (token rejestracyjny) czyta z /dev/tty.
set -Eeuo pipefail

REPO=/opt/wot-twitch-drops-dashboard-v2
GH_REPO=Divithy-IT/wot-twitch-drops-dashboard-v2
ORIGIN_URL=https://github.com/$GH_REPO.git
ORIGIN_MAIN=refs/remotes/origin/main
GH_USER=mlemanczyk
RUNNER_USER=github-runner-wot
RUNNER_DIR=/opt/actions-runner-wot-drops
RUNNER_NAME=lemanczyk-vps
RUNNER_LABELS=lemanczyk-vps
RUNNER_VERSION=2.339.0
RUNNER_SHA256=f0838d46be1acab720e7d01fdb60ff7b3b5b6c763c3de9d045aadfcbbb4a1599
RUNNER_URL=https://github.com/actions/runner/releases/download/v$RUNNER_VERSION/actions-runner-linux-x64-$RUNNER_VERSION.tar.gz
WRAPPER=/usr/local/sbin/wot-drops-v2-deploy
SUDOERS=/etc/sudoers.d/54-wot-drops-v2-deploy
FORBIDDEN_GROUPS=(sudo docker admin wheel)

step=start
work=
token=
summary=()
warnings=()
plan_result=

say() { printf '%s\n' "$*"; }
section() {
    step=$1
    printf '\n== %s\n' "$1"
}
done_() {
    summary+=("ZROBIONO   $1")
    say "  zrobiono: $1"
}
skip() {
    summary+=("POMINIĘTO  $1")
    say "  pominięto: $1"
}
warn() {
    warnings+=("$1")
    say "  UWAGA: $1"
}
fail() {
    printf '\nBŁĄD (%s): %s\n' "$step" "$1" >&2
    if [ $# -gt 1 ]; then
        printf 'Co zrobić: %s\n' "$2" >&2
    fi
    printf 'Po poprawieniu uruchom to samo polecenie ponownie - skrypt jest idempotentny.\n' >&2
    exit 1
}
on_error() {
    local code=$?
    printf '\nBŁĄD (%s): polecenie w linii %s zakończyło się kodem %s.\n' "$step" "$1" "$code" >&2
    printf 'Co zrobić: przeczytaj komunikat powyżej, popraw przyczynę i uruchom to samo polecenie ponownie.\n' >&2
}
cleanup() {
    token=
    if [ -n "$work" ]; then
        rm -rf "$work"
    fi
}
gh_as_user() {
    sudo -u "$GH_USER" env TMPDIR="/home/$GH_USER/tmp" gh "$@"
}
gh_available() {
    command -v gh >/dev/null 2>&1 && id "$GH_USER" >/dev/null 2>&1 &&
        sudo -u "$GH_USER" mkdir -p "/home/$GH_USER/tmp"
}

check_github_settings() {
    section "0. Ustawienia GitHuba"
    local policy
    if gh_available && policy=$(gh_as_user api "repos/$GH_REPO/actions/permissions/fork-pr-contributor-approval" --jq .approval_policy 2>/dev/null); then
        if [ "$policy" = all_external_contributors ]; then
            skip "zatwierdzanie workflow z forków: all_external_contributors"
        else
            warn "zatwierdzanie workflow z forków: '$policy' - ustaw 'Require approval for all external contributors' (Settings -> Actions -> General)"
        fi
    else
        warn "nie udało się sprawdzić zatwierdzania workflow z forków przez gh - sprawdź ręcznie Settings -> Actions -> General"
    fi
}

check_repo() {
    section "1. Kontrola $REPO"
    [ -d "$REPO/.git" ] || fail "$REPO nie jest repozytorium Git" "sprawdź ścieżkę wdrożenia; deployer obsługuje wyłącznie $REPO"
    local path owner mode
    for path in "$REPO" "$REPO/.git"; do
        read -r owner mode < <(stat -c '%u %a' "$path")
        [ "$owner" = 0 ] || fail "$path nie należy do roota (uid $owner)" \
            "ustal, kto zmienił właściciela, i przywróć root:root wyłącznie dla $path (nie rekurencyjnie: data/ należy do UID 1000)"
        if ((8#$mode & 8#022)); then
            fail "$path ma prawo zapisu dla grupy lub innych ($mode)" "chmod go-w $path"
        fi
    done
    git -C "$REPO" fetch --quiet --no-tags "$ORIGIN_URL" "+refs/heads/main:$ORIGIN_MAIN" ||
        fail "nie udało się pobrać main z GitHuba" "sprawdź łączność: git ls-remote $ORIGIN_URL"
    local dirty
    dirty=$(git -C "$REPO" status --porcelain)
    if [ -n "$dirty" ]; then
        printf '%s\n' "$dirty" >&2
        fail "checkout w $REPO ma lokalne zmiany" "ustal, czym są pliki powyżej; nie usuwaj ich bez sprawdzenia (docs/DEPLOYMENT.md, krok 1)"
    fi
    git -C "$REPO" merge-base --is-ancestor HEAD "$ORIGIN_MAIN" ||
        fail "wdrożony commit $(git -C "$REPO" rev-parse --short HEAD) nie jest przodkiem origin/main" \
            "zrób backup (./scripts/backup.sh) i doprowadź $REPO do commita z GitHuba (docs/DEPLOYMENT.md, krok 1)"
    [ -d "$REPO/data/config" ] || fail "brak $REPO/data/config" "najpierw sudo ./scripts/init.sh"
    skip "$REPO: właściciel root, bez zapisu dla g/o, czysty, HEAD $(git -C "$REPO" rev-parse --short HEAD) na origin/main"
}

setup_account() {
    section "2. Konto $RUNNER_USER"
    if id "$RUNNER_USER" >/dev/null 2>&1; then
        skip "konto $RUNNER_USER istnieje"
    else
        useradd --system --create-home --home-dir "$RUNNER_DIR" --shell /bin/bash "$RUNNER_USER"
        done_ "konto $RUNNER_USER z katalogiem $RUNNER_DIR"
    fi
    local home groups group
    home=$(getent passwd "$RUNNER_USER" | cut -d: -f6)
    [ "$home" = "$RUNNER_DIR" ] || fail "katalog domowy $RUNNER_USER to $home, oczekiwano $RUNNER_DIR" \
        "usermod -d $RUNNER_DIR $RUNNER_USER albo usuń konto i uruchom ponownie"
    groups=" $(id -nG "$RUNNER_USER") "
    for group in "${FORBIDDEN_GROUPS[@]}"; do
        if [[ $groups == *" $group "* ]]; then
            fail "$RUNNER_USER należy do grupy $group - to daje uprawnienia roota" "gpasswd -d $RUNNER_USER $group"
        fi
    done
    install -d -m 0750 -o "$RUNNER_USER" -g "$RUNNER_USER" "$RUNNER_DIR"
    skip "$RUNNER_USER poza grupami ${FORBIDDEN_GROUPS[*]}"
}

fetch_token() {
    if gh_available && token=$(gh_as_user api -X POST "repos/$GH_REPO/actions/runners/registration-token" --jq .token 2>/dev/null) &&
        [[ $token =~ ^[A-Za-z0-9]{20,}$ ]]; then
        say "  token rejestracyjny pobrany przez gh (konto $GH_USER)"
        return
    fi
    token=
    say "  Nie udało się pobrać tokenu przez gh."
    say "  Wygeneruj go: GitHub -> $GH_REPO -> Settings -> Actions -> Runners -> New self-hosted runner"
    say "  (wartość po --token w poleceniu ./config.sh, ważna godzinę)."
    if ! read -rsp '  Token rejestracyjny (nie będzie widoczny): ' token </dev/tty; then
        fail "brak terminala do wpisania tokenu" "uruchom skrypt w interaktywnej sesji SSH albo zaloguj gh na koncie $GH_USER"
    fi
    printf '\n'
    [[ $token =~ ^[A-Za-z0-9]{20,}$ ]] || fail "token ma niepoprawny format" "skopiuj sam token, bez spacji i '--token'"
}

configure_runner() {
    local url=https://github.com/$GH_REPO
    fetch_token
    # Token idzie przez środowisko (ACTIONS_RUNNER_INPUT_TOKEN), nie przez argv,
    # więc nie widać go w ps. Gdyby ta wersja runnera go nie przyjęła, jedna
    # próba z --token; argument istnieje tylko na czas rejestracji.
    if ACTIONS_RUNNER_INPUT_TOKEN=$token runuser -u "$RUNNER_USER" -- \
        bash -c 'cd "$1" && ./config.sh --url "$2" --name "$3" --labels "$4" --work _work --unattended --replace' \
        _ "$RUNNER_DIR" "$url" "$RUNNER_NAME" "$RUNNER_LABELS" </dev/null; then
        token=
        return
    fi
    if [ -f "$RUNNER_DIR/.runner" ]; then
        token=
        return
    fi
    say "  ponawiam rejestrację z tokenem w argumencie"
    TOKEN=$token runuser -u "$RUNNER_USER" -- \
        bash -c 'cd "$1" && exec ./config.sh --url "$2" --name "$3" --labels "$4" --work _work --unattended --replace --token "$TOKEN"' \
        _ "$RUNNER_DIR" "$url" "$RUNNER_NAME" "$RUNNER_LABELS" </dev/null ||
        fail "rejestracja runnera nie powiodła się" "sprawdź komunikat config.sh powyżej; token jest ważny godzinę"
    token=
}

setup_runner() {
    section "5. Runner GitHub Actions"
    if [ -x "$RUNNER_DIR/config.sh" ]; then
        skip "pliki runnera są w $RUNNER_DIR"
    else
        local archive=$work/actions-runner.tar.gz
        curl -fsSL --retry 3 -o "$archive" "$RUNNER_URL" ||
            fail "nie udało się pobrać runnera v$RUNNER_VERSION" "sprawdź łączność z github.com"
        printf '%s  %s\n' "$RUNNER_SHA256" "$archive" | sha256sum -c --quiet - ||
            fail "suma SHA-256 archiwum runnera się nie zgadza" "nie instaluj; porównaj z wydaniem v$RUNNER_VERSION na github.com/actions/runner/releases"
        tar --no-same-owner -xzf "$archive" -C "$RUNNER_DIR"
        chown -R "$RUNNER_USER:$RUNNER_USER" "$RUNNER_DIR"
        done_ "runner v$RUNNER_VERSION rozpakowany (SHA-256 zgodna)"
    fi
    if ldconfig -p | grep libicu >/dev/null; then
        skip "zależności systemowe runnera (libicu jest)"
    else
        "$RUNNER_DIR/bin/installdependencies.sh"
        done_ "zależności systemowe runnera"
    fi
    if [ -f "$RUNNER_DIR/.runner" ]; then
        skip "runner już zarejestrowany w $GH_REPO"
    else
        configure_runner
        done_ "runner '$RUNNER_NAME' (etykieta $RUNNER_LABELS) zarejestrowany w $GH_REPO"
    fi
    local unit=
    if [ -f "$RUNNER_DIR/.service" ]; then
        unit=$(cat "$RUNNER_DIR/.service")
    fi
    if [ -n "$unit" ] && systemctl cat "$unit" >/dev/null 2>&1; then
        skip "usługa $unit zainstalowana"
    else
        (cd "$RUNNER_DIR" && ./svc.sh install "$RUNNER_USER")
        unit=$(cat "$RUNNER_DIR/.service")
        done_ "usługa $unit zainstalowana"
    fi
    if systemctl is-active --quiet "$unit"; then
        skip "usługa $unit działa"
    else
        systemctl start "$unit"
        sleep 3
        systemctl is-active --quiet "$unit" ||
            fail "usługa $unit nie wystartowała" "journalctl -u $unit -n 50"
        done_ "usługa $unit uruchomiona"
    fi
}

install_from_main() {
    # install_from_main <ścieżka w repo> <plik tymczasowy>
    git -C "$REPO" show "$ORIGIN_MAIN:$1" >"$2"
}

setup_wrapper() {
    section "3. Wrapper $WRAPPER"
    install_from_main deploy/bin/wot-drops-v2-deploy "$work/wrapper"
    bash -n "$work/wrapper" || fail "wrapper z origin/main ma błąd składni" "nie instaluj; popraw deploy/bin/wot-drops-v2-deploy w repo"
    if [ -f "$WRAPPER" ] && cmp -s "$work/wrapper" "$WRAPPER" && [ "$(stat -c '%U:%G %a' "$WRAPPER")" = "root:root 755" ]; then
        skip "wrapper aktualny"
    else
        install -m 0755 -o root -g root "$work/wrapper" "$WRAPPER"
        done_ "wrapper zainstalowany z origin/main"
    fi
}

setup_sudoers() {
    section "4. Sudoers $SUDOERS"
    install_from_main "deploy/sudoers/$(basename "$SUDOERS")" "$work/sudoers"
    visudo -cqf "$work/sudoers" || fail "plik sudoers z origin/main nie przechodzi visudo" "nie instaluj; popraw deploy/sudoers w repo"
    if [ -f "$SUDOERS" ] && cmp -s "$work/sudoers" "$SUDOERS" && [ "$(stat -c '%U:%G %a' "$SUDOERS")" = "root:root 440" ]; then
        skip "sudoers aktualny"
    else
        install -m 0440 -o root -g root "$work/sudoers" "$SUDOERS"
        if ! visudo -cq; then
            rm -f "$SUDOERS"
            fail "po instalacji visudo -c zgłasza błąd - plik usunięty" "sprawdź pozostałe pliki w /etc/sudoers.d: visudo -c"
        fi
        done_ "sudoers zainstalowany z origin/main"
    fi
    local rules
    rules=$(sudo -l -U "$RUNNER_USER" 2>/dev/null | grep -c "$WRAPPER" || true)
    if [ "$rules" -ge 1 ]; then
        say "  sudo -l -U $RUNNER_USER:"
        sudo -l -U "$RUNNER_USER" | sed -n '/may run the following/,$p' | sed 's/^/    /'
    else
        warn "sudo -l -U $RUNNER_USER nie pokazuje $WRAPPER"
    fi
}

check_runner_online() {
    local status='' attempt
    gh_available || {
        warn "nie sprawdzono przez gh, czy runner jest online - zobacz Settings -> Actions -> Runners"
        return
    }
    for attempt in 1 2 3 4 5 6; do
        status=$(gh_as_user api "repos/$GH_REPO/actions/runners" \
            --jq ".runners[] | select(.name == \"$RUNNER_NAME\") | .status" 2>/dev/null || true)
        [ "$status" = online ] && break
        [ "$attempt" -lt 6 ] && sleep 5
    done
    if [ "$status" = online ]; then
        skip "runner '$RUNNER_NAME' online w GitHubie"
    else
        warn "runner '$RUNNER_NAME' ma w GitHubie status '${status:-brak}' - sprawdź Settings -> Actions -> Runners"
    fi
}

run_plan() {
    section "6. Plan wdrożenia (bez zmian na produkcji)"
    install_from_main deploy/deploy.py "$work/deploy.py"
    local output
    if ! output=$(/usr/bin/python3 -I "$work/deploy.py" --repo "$REPO" --target "$ORIGIN_MAIN" 2>&1); then
        printf '%s\n' "$output" | sed 's/^/  /' >&2
        fail "deployer odmówił planu" "przeczytaj DEPLOY_REFUSED powyżej (docs/DEPLOYMENT.md, Diagnostyka)"
    fi
    printf '%s\n' "$output" | sed 's/^/  /'
    plan_result=$(printf '%s\n' "$output" | grep '^PLAN_OK' || true)
    [ -n "$plan_result" ] || fail "plan nie zakończył się PLAN_OK" "przeczytaj wydruk powyżej"
}

print_summary() {
    section "Podsumowanie"
    local line
    for line in "${summary[@]}"; do
        say "  $line"
    done
    for line in "${warnings[@]}"; do
        say "  UWAGA      $line"
    done
    say "  $plan_result"
    say ""
    say "SETUP_OK - konfiguracja VPS zakończona. Wdrożenie NIE zostało uruchomione."
    say ""
    say "Krok 7, gdy miner może się zrestartować:"
    say "  GitHub -> $GH_REPO -> Actions -> Deploy -> Run workflow -> Branch: main"
    say "  albo: sudo -u $GH_USER gh workflow run Deploy --repo $GH_REPO --ref main"
    say "Od tej chwili każdy push na main z zielonym Check wdraża się automatycznie."
}

main() {
    exec </dev/null
    trap 'on_error $LINENO' ERR
    trap cleanup EXIT
    if [ "$(id -u)" -ne 0 ]; then
        fail "skrypt musi działać jako root" "uruchom w sesji roota (sudo -i) to samo polecenie"
    fi
    umask 022
    work=$(mktemp -d /run/wot-drops-v2-setup.XXXXXX)
    check_github_settings
    check_repo
    setup_account
    # Wrapper i sudoers przed runnerem: runner od razu po starcie może
    # odebrać zakolejkowany job Deploy.
    setup_wrapper
    setup_sudoers
    setup_runner
    check_runner_online
    run_plan
    print_summary
}

main "$@"
