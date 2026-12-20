"""Prepare matching RNG/API environment files without printing secret values."""
from __future__ import annotations

import argparse
import base64
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from dotenv import dotenv_values


TOKEN = "MINI_ROULETTE_RNG_SERVICE_TOKEN"
SIGNING = "MINI_ROULETTE_RNG_SIGNING_KEY"
ENCRYPTION = "MINI_ROULETTE_RNG_ENCRYPTION_KEY"
DATABASE = "MINI_ROULETTE_RNG_DATABASE_URL"


def encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def decode_key(value: str) -> bytes:
    decoded = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    if len(decoded) != 32:
        raise ValueError("RNG keys must encode exactly 32 bytes.")
    return decoded


def write_env(path: Path, values: dict[str, str]) -> None:
    # Exclusive creation prevents accidental replacement of production keys.
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        for name, value in values.items():
            handle.write(f"{name}={value}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--new", action="store_true", help="Only for a new RNG installation.")
    source.add_argument("--rng-env", type=Path, help="Existing private RNG environment file; preserves its keys.")
    parser.add_argument("--rng-url", default="http://sat-mini-roulette-rng:10000")
    parser.add_argument("--output", type=Path, default=Path("env/mini-roulette"))
    args = parser.parse_args()

    if args.new:
        values = {
            TOKEN: secrets.token_urlsafe(32),
            SIGNING: encode(secrets.token_bytes(32)),
            ENCRYPTION: encode(secrets.token_bytes(32)),
            DATABASE: "",
        }
    else:
        existing = dotenv_values(args.rng_env, interpolate=False)
        values = {name: existing.get(name) or "" for name in (TOKEN, SIGNING, ENCRYPTION, DATABASE)}
        if not all(values.values()):
            parser.error("The existing RNG environment must include its token, both keys and database URL.")

    try:
        signing_key = decode_key(values[SIGNING])
        decode_key(values[ENCRYPTION])
        if len(values[TOKEN]) < 32 or any("\n" in value or "\r" in value for value in values.values()):
            raise ValueError("Invalid RNG credential format.")
    except ValueError as error:
        parser.error(str(error))

    public_key = Ed25519PrivateKey.from_private_bytes(signing_key).public_key()
    api_values = {
        "MINI_ROULETTE_RNG_URL": args.rng_url,
        TOKEN: values[TOKEN],
        "MINI_ROULETTE_RNG_PUBLIC_KEY": encode(public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)),
    }
    # Require a new output directory so the secret files can be written safely.
    args.output.mkdir(parents=True, mode=0o700, exist_ok=False)
    write_env(args.output / "rng.env", values)
    write_env(args.output / "api-worker.env", api_values)
    print(f"Created two private environment files in {args.output}.")
    print("Use rng.env for sat-mini-roulette-rng and api-worker.env for both sat-api and sat-mini-roulette-worker.")
    if not values[DATABASE]:
        print("Set MINI_ROULETTE_RNG_DATABASE_URL to the dedicated RNG PostgreSQL database before starting the service.")


if __name__ == "__main__":
    main()
