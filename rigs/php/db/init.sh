#!/bin/sh
# Second database for Joomla, owned by the same throwaway user.
mariadb -uroot -p"$MARIADB_ROOT_PASSWORD" <<SQL
CREATE DATABASE IF NOT EXISTS joomla CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
GRANT ALL PRIVILEGES ON joomla.* TO '$MARIADB_USER'@'%';
FLUSH PRIVILEGES;
SQL
