#!/usr/bin/env bash
# Runs only in the disposable official GLPI CI container.
set -euo pipefail
key="$1"; mode="$2"; selected="$3"
core=/var/www/glpi
plugin="$core/plugins/$key"
if [[ ! "$key" =~ ^[a-z][a-z0-9]+$ || ! -d "$core/vendor" || ! -f /snapshot/composer.json ]]; then
    echo 'Invalid CI container or plugin snapshot' >&2; exit 1
fi
mkdir -p "$plugin"
cp -a /snapshot/. "$plugin/"
chown -R www-data:www-data "$plugin"
cd "$plugin"
as_www() { sudo --set-home --user=www-data --preserve-env "$@"; }
as_www git init -q
as_www git add -A
as_www composer install --ansi --no-interaction --no-progress --prefer-dist

failed=0
summary=()
step() {
    local label="$1"; shift
    printf '\n===== %s =====\n' "$label"
    if "$@"; then summary+=("PASS $label"); else
        local status=$?; summary+=("FAIL $label ($status)"); failed=1
    fi
}
want() { [[ "$selected" == all || "$selected" == "$1" ]]; }
# Use plugin-local tools first, then the official core tools as in the pinned workflow.
tool() {
    local binary="$1"; shift
    if [[ -f "vendor/bin/$binary" ]]; then as_www php "vendor/bin/$binary" "$@"
    elif [[ -f "../../vendor/bin/$binary" ]]; then as_www php "../../vendor/bin/$binary" "$@"
    else echo "Missing tool: $binary" >&2; return 1; fi
}
licence() {
    if [[ -f vendor/bin/licence-headers-check ]]; then
        tool licence-headers-check --ansi --no-interaction
    elif [[ -f ../../vendor/bin/licence-headers-check ]]; then
        tool licence-headers-check --ansi --no-interaction --header-file=tools/HEADER -d .
    else
        as_www php ../../bin/console tools:licence_headers_check --ansi --no-interaction --plugin="$key"
    fi
}
style() { export PHP_CS_FIXER_IGNORE_ENV=1; tool php-cs-fixer check --config=.php-cs-fixer.php --no-interaction --show-progress none; }
if want lint; then step 'PHP Parallel Lint' tool parallel-lint --show-deprecated --colors --exclude ./lib/ --exclude ./node_modules/ --exclude ./vendor/ --no-progress .; fi
if want style; then step 'PHP-CS-Fixer' style; fi
if want phpstan; then step PHPStan tool phpstan analyze --ansi --memory-limit=2G --no-interaction --no-progress; fi
if want psalm; then step Psalm tool psalm --long-progress --output-format=github; fi
if want rector; then step Rector tool rector process --dry-run --ansi; fi
if want licence; then step 'Licence headers' licence; fi
if want twig; then step TwigCS tool twigcs; fi
prepare_test() {
    # Fresh network and database created by the host runner, never a production instance.
    local ready=0
    for ((i=0;i<90;i++)); do
        if php -r 'mysqli_report(MYSQLI_REPORT_OFF); $db = @new mysqli("db", "root", "", "glpi"); exit($db->connect_errno ? 1 : 0);' >/dev/null 2>&1; then ready=1; break; fi
        sleep 2
    done
    if [[ "$ready" != 1 ]]; then echo 'Test database not ready' >&2; return 1; fi
    (
        cd "$core" || exit 1
        as_www php bin/console database:install --ansi --no-interaction --db-name=glpi --db-host=db --db-user=root --db-password='' --strict-configuration &&
        as_www php bin/console config:set url_base http://localhost &&
        as_www php bin/console config:set url_base_api http://localhost/apirest.php &&
        as_www php bin/console plugin:install --ansi --no-interaction --username=glpi "$key" &&
        as_www php bin/console plugin:activate --ansi --no-interaction "$key" &&
        service apache2 start
    )
}
if [[ "$mode" == full ]] && want phpunit; then
    step 'Test environment setup' prepare_test
    if [[ "${summary[-1]}" == 'PASS Test environment setup' ]]; then
        # Match the CI testdox adjustment in the disposable copy only.
        as_www sed -i 's/ testdox="true"//gI' phpunit.xml
        step PHPUnit tool phpunit --colors=always
    else
        summary+=('SKIP PHPUnit (setup failed)')
    fi
fi
printf '\n===== Check summary =====\n'
printf '%s\n' "${summary[@]}"
exit "$failed"
