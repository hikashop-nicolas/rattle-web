# PHP-FPM with the extensions WordPress and Joomla need, plus their pinned code.
FROM php:8.4-fpm@sha256:cac1a98c3857bd820ae1d73d09a12e959dfa33fb4c6c1333cf8b2229a52ee25f

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpng-dev libjpeg62-turbo-dev libwebp-dev libfreetype-dev libzip-dev libicu-dev \
      mariadb-client openssl \
 && docker-php-ext-configure gd --with-jpeg --with-webp --with-freetype \
 && docker-php-ext-install -j"$(nproc)" gd mysqli pdo_mysql zip intl exif opcache \
 && rm -rf /var/lib/apt/lists/*

ADD --checksum=sha256:acacf7a3a824549863e0815ad0f6b2733af8e57483957d44144bf1ba0fa8fc40 \
    https://downloads.wordpress.org/release/wordpress-7.2.tar.gz /opt/dist/wordpress.tar.gz
ADD --checksum=sha256:b8987dfdef77427af23f5133670d847411f922fceefac24154a191905fb32283 \
    https://github.com/joomla/joomla-cms/releases/download/6.2.2/Joomla_6.2.2-Stable-Full_Package.tar.gz /opt/dist/joomla.tar.gz
ADD --checksum=sha256:9fa301a5a49818abc77f5a0c70656978487cefc53150c1abc3ac2562d733a161 \
    https://github.com/wp-cli/wp-cli/releases/download/v3.0.1/wp-cli-3.0.1.phar /usr/local/bin/wp
RUN chmod 0755 /usr/local/bin/wp && chmod 0644 /opt/dist/*.tar.gz

COPY php-rig.ini /usr/local/etc/php/conf.d/zz-rig.ini
COPY zz-rig.conf /usr/local/etc/php-fpm.d/zz-rig.conf
COPY rig-tool.sh /usr/local/bin/rig-tool
RUN chmod 0755 /usr/local/bin/rig-tool && mkdir -p /run/fpm /snap
ENV WP_CLI_CACHE_DIR=/tmp/wp-cli-cache
