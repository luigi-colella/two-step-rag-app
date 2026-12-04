#!/usr/bin/env bash
# Starts RabbitMQ with the versioned topology (definitions.json) and the application user.
#
# A node that imports definitions at boot does not create a default user or virtual host,
# and committed files must not contain credentials. So the user is written here, at start,
# from RABBITMQ_USER and RABBITMQ_PASSWORD (hashed, never stored in plain text), next to a
# copy of the topology; rabbitmq.conf points load_definitions at that directory.
set -euo pipefail

: "${RABBITMQ_USER:?RABBITMQ_USER is required}"
: "${RABBITMQ_PASSWORD:?RABBITMQ_PASSWORD is required}"

if [[ ! "$RABBITMQ_USER" =~ ^[A-Za-z0-9._-]+$ ]]; then
	echo >&2 "error: RABBITMQ_USER may contain only letters, digits, '.', '_' and '-'"
	exit 1
fi

definitions_dir=/tmp/rabbitmq-definitions
rm -rf "$definitions_dir"
mkdir -p "$definitions_dir"
cp /etc/rabbitmq/definitions.json "$definitions_dir/10-topology.json"

password_hash="$(rabbitmqctl -q hash_password "$RABBITMQ_PASSWORD")"
cat >"$definitions_dir/20-users.json" <<EOF
{
  "users": [
    {
      "name": "$RABBITMQ_USER",
      "password_hash": "$password_hash",
      "hashing_algorithm": "rabbit_password_hashing_sha256",
      "tags": ["administrator"]
    }
  ],
  "permissions": [
    {
      "user": "$RABBITMQ_USER",
      "vhost": "/",
      "configure": ".*",
      "write": ".*",
      "read": ".*"
    }
  ]
}
EOF
chmod -R a+rX "$definitions_dir"

exec docker-entrypoint.sh "$@"
