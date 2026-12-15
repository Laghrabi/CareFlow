#!/bin/bash

set -e

if [ ! -f .env ]; then
	cp .env.example .env
	echo "Created .env from .env.example — fill in your secrets and re-run 'make'."
	exit 1
fi

source .env

for var in $(grep -E '^[A-Z0-9_]+=' .env.example | cut -d= -f1); do
	if [ -z "${!var}" ]; then
		echo "ERROR: '$var' is missing or empty in .env" >&2
		exit 1
	fi
done
