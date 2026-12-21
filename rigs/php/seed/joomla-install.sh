#!/bin/sh
# Installs Joomla with its CLI installer. Runs in the fpm container as www-data.
set -eu
cd /srv/joomla
php installation/joomla.php install --no-interaction \
  --site-name="Rig Joomla" --admin-email=admin@example.com --admin-user="Rig Admin" \
  --admin-username=admin --admin-password="$JOOMLA_ADMIN_PASSWORD" \
  --db-type=mysqli --db-host=db --db-user=rig --db-pass="$DB_PASSWORD" --db-name=joomla \
  --db-prefix=jos_ --db-encryption=0 >/dev/null
rm -rf installation
# Search-engine-friendly URLs without index.php, UTC, no mail, no outbound update checks.
php -r '
$f = "configuration.php"; $c = file_get_contents($f);
$set = ["sef_rewrite" => "true", "offset" => "\x27UTC\x27", "mailonline" => "false", "caching" => "0", "error_reporting" => "\x27none\x27", "lifetime" => "60"];
foreach ($set as $k => $v) { $c = preg_replace("/public \\\$$k = [^;]*;/", "public \$$k = $v;", $c, 1, $n); if (!$n) { fwrite(STDERR, "no $k\n"); exit(1); } }
file_put_contents($f, $c);'
# Basic authentication for the Web Services API (Authorization header, as the compare tool sends).
mariadb -hdb -urig -p"$DB_PASSWORD" joomla -e "
UPDATE jos_extensions SET enabled=1 WHERE type='plugin' AND folder='api-authentication' AND element='basic';
UPDATE jos_extensions SET enabled=0 WHERE type='plugin' AND element IN ('stats','jooa11y','guidedtours') ;
UPDATE jos_extensions SET enabled=0 WHERE type='plugin' AND folder='quickicon';
UPDATE jos_extensions SET enabled=1 WHERE type='plugin' AND folder='webservices';
-- Popular articles sorts equal hit counts in no fixed order: not a front's doing, so off.
UPDATE jos_modules SET published=0 WHERE client_id=1 AND module='mod_popular';"
echo "joomla installed"
