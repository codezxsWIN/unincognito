# Tenant provider keys

Sign in and open **Provider keys** from the dashboard, or visit `/settings/keys`.
Paste a Tavily key for search and optionally a HIBP key for breach metadata.
The fields are password inputs. Saving replaces that provider's previous value;
the page and API show only the last four characters. Remove a key with its
Remove button. Configured means stored, not verified by a live vendor request.

The server requires `MASTER_ENCRYPTION_KEY`: exactly 32 random bytes encoded
as base64. It is separate from `SESSION_SIGNING_KEY`. Generate keys locally
and keep their values in the private server environment or ignored `.env` file.
Production startup refuses a missing master key. Development can run without
one, but provider settings return an explicit unavailable error.

Each tenant has a randomly generated 256-bit data encryption key. AES-GCM
encrypts each provider credential, and the server master key wraps the tenant
key. Fresh 96-bit nonces are used for every encryption. Authenticated context
binds envelopes to the tenant and provider, so copying ciphertext between
tenants or providers does not decrypt. The database contains ciphertext,
wrapped encryption keys, timestamps and the permitted last-four mask.

SaaS engine construction reads credentials from that tenant's vault and uses
an immutable per-run snapshot. An explicit empty snapshot disables all global
provider credentials. The SaaS factory selects Tavily and partitions receipts
under `tenants/<id>/receipts`. The standalone local CLI retains its environment
configuration. No worker changes `os.environ` to select a tenant.

Plaintext key reads and rotations write reference-only audit events in the same
transaction. Settings never return decrypted values. Known credential values
are removed from response receipts and logs; credential-bearing URLs are
refused. A redacted response hash describes the persisted redacted body.

## Rotate the master key offline

Stop application writers. Back up the database and the current master key.
Set `MASTER_ENCRYPTION_KEY` to the current value and
`NEW_MASTER_ENCRYPTION_KEY` to the replacement, then run:

```sh
python -m unincognito.key_admin rotate-master --data data/saas
```

`DATABASE_URL` selects PostgreSQL instead of the local store. The command
rewraps tenant encryption keys atomically; provider ciphertext is unchanged.
It prints counts only. If any envelope fails validation, all changes roll back.
After success, replace the application's master secret with the new value,
remove the temporary replacement setting, and restart. Keep a matching key
with each database backup: losing it prevents decryption of saved credentials.

Encryption reference: [Cryptography AES-GCM](https://cryptography.io/en/latest/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCM).
