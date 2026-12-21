#!/bin/sh
# Installs WordPress and its fixed sample content. Runs in the fpm container as www-data.
set -eu
cd /srv/wordpress
wpc() { wp --path=/srv/wordpress "$@"; }

salts=$(php -r 'foreach (["AUTH_KEY","SECURE_AUTH_KEY","LOGGED_IN_KEY","NONCE_KEY","AUTH_SALT","SECURE_AUTH_SALT","LOGGED_IN_SALT","NONCE_SALT"] as $k) echo "define(\"$k\", \"".bin2hex(random_bytes(32))."\");\n";')
printf '%s\n%s\n' "$salts" "
define('DISABLE_WP_CRON', true);
define('WP_HTTP_BLOCK_EXTERNAL', true);
define('AUTOMATIC_UPDATER_DISABLED', true);
define('WP_ENVIRONMENT_TYPE', 'local');
define('WP_DEBUG', false);" | wpc config create --dbname=wp --dbuser=rig --dbpass="$DB_PASSWORD" --dbhost=db \
  --skip-check --skip-salts --extra-php --quiet

wpc core install --url=https://wp.localhost --title="Rig Blog" --admin_user=admin \
  --admin_password="$WP_ADMIN_PASSWORD" --admin_email=admin@example.com --skip-email --quiet
wpc option update timezone_string UTC --quiet
wpc option update posts_per_page 3 --quiet
wpc option update blogdescription "Sample content for the rattle-web PHP rig" --quiet
wpc rewrite structure '/%postname%/' --quiet
wpc post delete 1 2 3 --force --quiet 2>/dev/null || true

news=$(wpc term create category News --slug=news --porcelain)
guides=$(wpc term create category Guides --slug=guides --porcelain)
wpc term create post_tag Alpha --slug=alpha --quiet
wpc term create post_tag Beta --slug=beta --quiet

post() { # post TITLE SLUG DATE CATEGORY TAGS [extra args]
  t=$1 s=$2 d=$3 c=$4 g=$5; shift 5
  wpc post create --post_type=post --post_title="$t" --post_name="$s" --post_date="$d" \
    --post_category="$c" --tags_input="$g" --post_author=1 --porcelain \
    --post_content="<!-- wp:paragraph --><p>$t: sample text for the rig. Searchable word: rigmarole.</p><!-- /wp:paragraph -->" "$@"
}
p1=$(post "Hello Rig" hello-rig "2024-03-01 10:00:00" "$news" alpha --post_status=publish)
post "Second News" second-news "2024-03-05 09:30:00" "$news" "alpha,beta" --post_status=publish >/dev/null
post "Third News" third-news "2024-03-09 08:15:00" "$news" beta --post_status=publish >/dev/null
post "A Guide" a-guide "2024-04-02 12:00:00" "$guides" beta --post_status=publish >/dev/null
post "Older Guide" older-guide "2024-02-11 16:45:00" "$guides" "" --post_status=publish >/dev/null
post "Members Only" members-only "2024-04-10 11:00:00" "$news" "" --post_status=publish --post_password="$POST_PASSWORD" >/dev/null
post "Draft Secret" draft-secret "2024-04-11 11:00:00" "$news" "" --post_status=draft >/dev/null
post "Scheduled Secret" scheduled-secret "2099-01-01 00:00:00" "$news" "" --post_status=future >/dev/null

about=$(wpc post create --post_type=page --post_title=About --post_name=about --post_status=publish \
  --post_date="2024-01-15 10:00:00" --post_content="<!-- wp:paragraph --><p>About this rig.</p><!-- /wp:paragraph -->" --porcelain)
wpc post create --post_type=page --post_title=Team --post_name=team --post_parent="$about" --post_status=publish \
  --post_date="2024-01-15 10:05:00" --post_content="<!-- wp:paragraph --><p>The team page.</p><!-- /wp:paragraph -->" --quiet
wpc post create --post_type=page --post_title=Contact --post_name=contact --post_status=publish \
  --post_date="2024-01-15 10:10:00" --post_content="<!-- wp:paragraph --><p>Write to admin@example.com.</p><!-- /wp:paragraph -->" --quiet

# A fixed image: 320x200 gradient drawn by GD, attached to the first post.
php -r '$i=imagecreatetruecolor(320,200); for($x=0;$x<320;$x++){imageline($i,$x,0,$x,199,imagecolorallocate($i,intdiv($x*255,320),90,200-intdiv($x*200,320)));} imagestring($i,5,90,90,"rattle-web rig",imagecolorallocate($i,255,255,255)); imagepng($i,"/tmp/rig-sample.png");'
wpc media import /tmp/rig-sample.png --post_id="$p1" --title="Rig sample" --alt="Rig sample image" --featured_image --quiet

wpc comment create --comment_post_ID="$p1" --comment_author=Reader --comment_author_email=reader@example.com \
  --comment_content="First comment on the rig." --comment_date="2024-03-02 10:00:00" --comment_approved=1 --quiet
wpc comment create --comment_post_ID="$p1" --comment_author=Admin --comment_author_email=admin@example.com \
  --comment_content="A reply from the admin." --comment_date="2024-03-02 11:00:00" --comment_approved=1 --user_id=1 --quiet
echo "wordpress seeded"
