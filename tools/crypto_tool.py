#!/usr/bin/env python3
"""Chiffrement des données du planning (le dépôt GitHub est PUBLIC).

Schéma hybride :
  * une paire de clés RSA-OAEP 3072 bits (SHA-256) ;
  * la clé PUBLIQUE est en clair dans crypto/keys.json : n'importe quel script (dont la tâche
    hebdomadaire) peut chiffrer de nouvelles données SANS connaître le mot de passe ;
  * la clé PRIVÉE est chiffrée en AES-256-GCM avec une clé dérivée du mot de passe
    (PBKDF2-HMAC-SHA256, 600 000 itérations, sel aléatoire de 16 octets) ;
  * chaque fichier de données est chiffré en AES-256-GCM avec une clé aléatoire,
    elle-même chiffrée (« enveloppée ») par la clé publique RSA.

Le navigateur fait l'opération inverse avec WebCrypto : mot de passe -> clé privée -> clé AES
-> données en clair. Rien en clair n'est jamais commité.

Usage :
    python3 tools/crypto_tool.py init            # crée crypto/keys.json (demande le mot de passe)
    python3 tools/crypto_tool.py passwd          # change le mot de passe
    python3 tools/crypto_tool.py decrypt FICHIER # déchiffre un fichier de données (debug)
"""
from __future__ import annotations

import base64
import getpass
import json
import os
import sys

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYS = os.path.join(ROOT, "crypto", "keys.json")
ITER = 600_000

b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
unb64 = base64.b64decode
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def _kdf(password: str, salt: bytes, iterations: int) -> bytes:
    # insensible à la casse et aux espaces (claviers de téléphone qui mettent une majuscule)
    password = password.strip().lower()
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt,
                      iterations=iterations).derive(password.encode("utf-8"))


def _wrap_private(priv, password: str) -> dict:
    der = priv.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_kdf(password, salt, ITER)).encrypt(iv, der, None)
    return {"kdf": "PBKDF2", "hash": "SHA-256", "iter": ITER, "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def load_keys() -> dict:
    with open(KEYS, encoding="utf-8") as f:
        return json.load(f)


def public_key():
    return serialization.load_der_public_key(unb64(load_keys()["publicKey"]))


def private_key(password: str):
    enc = load_keys()["privateKeyEnc"]
    key = _kdf(password, unb64(enc["salt"]), enc["iter"])
    der = AESGCM(key).decrypt(unb64(enc["iv"]), unb64(enc["ct"]), None)
    return serialization.load_der_private_key(der, password=None)


def encrypt_json(obj, pub=None) -> dict:
    pub = pub or public_key()
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    k, iv = AESGCM.generate_key(bit_length=256), os.urandom(12)
    return {"v": 1, "k": b64(pub.encrypt(k, OAEP)), "iv": b64(iv), "ct": b64(AESGCM(k).encrypt(iv, data, None))}


def decrypt_json(blob: dict, priv):
    k = priv.decrypt(unb64(blob["k"]), OAEP)
    return json.loads(AESGCM(k).decrypt(unb64(blob["iv"]), unb64(blob["ct"]), None))


def _ask_new_password() -> str:
    pw = os.environ.get("PLANNING_NEW_PASSWORD") or getpass.getpass("Nouveau mot de passe : ")
    if len(pw) < 12:
        sys.exit("Mot de passe trop court (12 caractères minimum).")
    if "PLANNING_NEW_PASSWORD" not in os.environ and getpass.getpass("Confirmer : ") != pw:
        sys.exit("Les mots de passe ne correspondent pas.")
    return pw


def cmd_init():
    if os.path.exists(KEYS):
        sys.exit(f"{KEYS} existe déjà ; utilisez « passwd » pour changer le mot de passe.")
    priv = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    pub_der = priv.public_key().public_bytes(serialization.Encoding.DER,
                                             serialization.PublicFormat.SubjectPublicKeyInfo)
    os.makedirs(os.path.dirname(KEYS), exist_ok=True)
    with open(KEYS, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "alg": "RSA-OAEP-3072-SHA256 + AES-256-GCM", "publicKey": b64(pub_der),
                   "privateKeyEnc": _wrap_private(priv, _ask_new_password())}, f, indent=1)
    print(f"Clés créées : {KEYS}")


def cmd_passwd():
    old = os.environ.get("PLANNING_PASSWORD") or getpass.getpass("Mot de passe actuel : ")
    priv = private_key(old)
    keys = load_keys()
    keys["privateKeyEnc"] = _wrap_private(priv, _ask_new_password())
    with open(KEYS, "w", encoding="utf-8") as f:
        json.dump(keys, f, indent=1)
    print("Mot de passe changé. Pensez à commiter crypto/keys.json.")


def cmd_decrypt(path):
    pw = os.environ.get("PLANNING_PASSWORD") or getpass.getpass("Mot de passe : ")
    with open(path, encoding="utf-8") as f:
        print(json.dumps(decrypt_json(json.load(f), private_key(pw)), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    {"init": lambda: cmd_init(), "passwd": lambda: cmd_passwd(),
     "decrypt": lambda: cmd_decrypt(sys.argv[2])}[sys.argv[1]]()
