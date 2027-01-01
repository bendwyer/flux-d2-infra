set -eu
# Omnigent takes only a hash of the secret, keyed by the cookie secret. Working it out here means
# either secret can change without anyone having to redo it.
OMNIGENT_MACHINE_CLIENT_SECRET_HASH=$(python -I -c '
import hashlib, hmac, os
key = bytes.fromhex(os.environ["OMNIGENT_OIDC_COOKIE_SECRET"])
print(hmac.new(key, os.environ["MACHINE_CLIENT_SECRET"].encode(), hashlib.sha256).hexdigest())
')
export OMNIGENT_MACHINE_CLIENT_SECRET_HASH
unset MACHINE_CLIENT_SECRET
exec python /app/entrypoint.py
