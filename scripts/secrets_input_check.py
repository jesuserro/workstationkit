#!/usr/bin/env python3
"""Structural validation of a local SOPS YAML input. No decryption, no values printed.

This proves the file is well-formed: a single safe-parsed mapping, no duplicate keys,
no anchors/aliases, only declared secret leaves (plus tolerated explicit empties), every
value a well-shaped SOPS ciphertext marker, and a plausible ``sops`` metadata block.
It does NOT authenticate or decrypt anything: the MAC, the recipients and the ciphertext
are not verified here. Only sops-nix with the machine's Age identity can do that.

Diagnostics carry line numbers and declared secret names only, never a value and never
an undeclared key name.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import re
import sys
from pathlib import Path

import yaml
from yaml.events import AliasEvent

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
B64 = r"[A-Za-z0-9+/]+={0,2}"
ENC = re.compile(
    rf"^ENC\[AES256_GCM,data:({B64}),iv:({B64}),tag:({B64}),type:(str|int|float|bytes|bool|comment)\]$"
)
IV_BYTES, TAG_BYTES = 32, 16
ARMOR_BEGIN = "-----BEGIN AGE ENCRYPTED FILE-----"
ARMOR_END = "-----END AGE ENCRYPTED FILE-----"
SOPS_KEYS = {
    "age", "mac", "lastmodified", "version",
    "kms", "gcp_kms", "azure_kv", "hc_vault", "pgp",
    "unencrypted_suffix", "encrypted_suffix", "unencrypted_regex", "encrypted_regex",
    "unencrypted_comment_regex", "encrypted_comment_regex", "mac_only_encrypted",
}


class StructureError(Exception):
    pass


class StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects aliases, anchors and duplicate mapping keys."""

    def compose_node(self, parent, index):
        if self.check_event(AliasEvent):
            raise StructureError(f"line {self.peek_event().start_mark.line + 1}: YAML alias is not allowed")
        if getattr(self.peek_event(), "anchor", None) is not None:
            raise StructureError(f"line {self.peek_event().start_mark.line + 1}: YAML anchor is not allowed")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                raise StructureError(f"line {key_node.start_mark.line + 1}: non-scalar mapping key")
            key = self.construct_object(key_node, deep=True)
            if not isinstance(key, str):
                raise StructureError(f"line {key_node.start_mark.line + 1}: mapping key is not a string")
            if key in seen:
                raise StructureError(f"line {key_node.start_mark.line + 1}: duplicate mapping key")
            seen.add(key)
        return super().construct_mapping(node, deep)


def declared_names() -> list[str]:
    try:
        text = (ROOT / "nix/modules/secrets.nix").read_text(encoding="utf-8")
        block = text.split("secretNames = [", 1)[1].split("];", 1)[0]
    except (OSError, IndexError):
        raise StructureError("declared secret names unavailable: pass --require NAME") from None
    return re.findall(r'"([^"]+)"', block)


def b64(part: str, label: str, size: int | None = None) -> None:
    try:
        raw = base64.b64decode(part, validate=True)
    except (binascii.Error, ValueError):
        raise StructureError(f"{label}: invalid base64") from None
    if not raw or (size is not None and len(raw) != size):
        raise StructureError(f"{label}: unexpected length")


def check_enc(value: object, label: str) -> None:
    if not isinstance(value, str):
        raise StructureError(f"{label}: ciphertext marker is not a string")
    match = ENC.fullmatch(value)
    if not match:
        raise StructureError(f"{label}: malformed ENC[...] ciphertext marker")
    data, iv, tag, _ = match.groups()
    b64(data, label)
    b64(iv, label, IV_BYTES)
    b64(tag, label, TAG_BYTES)


def check_sops(meta: object) -> None:
    if not isinstance(meta, dict):
        raise StructureError("sops: metadata is not a mapping")
    extra = set(meta) - SOPS_KEYS
    if extra:
        raise StructureError(f"sops: {len(extra)} unexpected metadata key(s)")
    for required in ("mac", "age", "lastmodified", "version"):
        if required not in meta:
            raise StructureError(f"sops.{required}: missing")
    check_enc(meta["mac"], "sops.mac")
    if not isinstance(meta["version"], str) or not meta["version"]:
        raise StructureError("sops.version: not a non-empty string")
    if not isinstance(meta["lastmodified"], str) or not meta["lastmodified"]:
        raise StructureError("sops.lastmodified: not a non-empty string")
    recipients = meta["age"]
    if not isinstance(recipients, list) or not recipients:
        raise StructureError("sops.age: no recipients")
    for index, entry in enumerate(recipients):
        label = f"sops.age[{index}]"
        if not isinstance(entry, dict) or set(entry) != {"recipient", "enc"}:
            raise StructureError(f"{label}: expected exactly recipient and enc")
        if not isinstance(entry["recipient"], str) or not entry["recipient"].startswith("age1"):
            raise StructureError(f"{label}.recipient: not an Age recipient")
        enc = entry["enc"]
        if not isinstance(enc, str):
            raise StructureError(f"{label}.enc: not a string")
        lines = enc.strip().splitlines()
        if len(lines) < 3 or lines[0] != ARMOR_BEGIN or lines[-1] != ARMOR_END:
            raise StructureError(f"{label}.enc: not an armored Age stanza")


def check_data(data: dict, names: list[str]) -> None:
    groups: dict[str, set[str]] = {}
    for name in names:
        group, leaf = name.split("/", 1)
        groups.setdefault(group, set()).add(leaf)
    for key in data:
        if key not in groups:
            raise StructureError("data: unexpected top-level key (undeclared group)")
    for name in names:
        group, leaf = name.split("/", 1)
        section = data.get(group)
        if not isinstance(section, dict) or leaf not in section:
            raise StructureError(f"declared secret is absent from the encrypted input: {name}")
    for group, section in data.items():
        if not isinstance(section, dict):
            raise StructureError(f"data.{group}: group is not a mapping")
        for leaf, value in section.items():
            declared = leaf in groups[group]
            # An explicit empty string is the one tolerated unencrypted leaf (SOPS stores it so).
            if value == "":
                continue
            if not declared:
                raise StructureError(f"data.{group}: undeclared non-empty leaf (value not shown)")
            check_enc(value, f"{group}/{leaf}")


def validate(path: Path, names: list[str]) -> None:
    if not path.is_file():
        raise StructureError(f"encrypted input is missing or not a regular file: {path}")
    if not path.stat().st_size:
        raise StructureError(f"encrypted input is empty: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise StructureError(f"encrypted input is unreadable or not UTF-8: {path}") from None
    try:
        docs = list(yaml.load_all(text, Loader=StrictLoader))
    except StructureError:
        raise
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"line {mark.line + 1}: " if mark else ""
        raise StructureError(f"{where}not valid YAML") from None
    if len(docs) != 1 or not isinstance(docs[0], dict):
        raise StructureError("root must be exactly one YAML mapping")
    root = dict(docs[0])
    if "sops" not in root:
        raise StructureError("no SOPS metadata block (not an encrypted SOPS YAML)")
    check_sops(root.pop("sops"))
    check_data(root, names)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--age-key", type=Path)
    parser.add_argument("--require", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        names = args.require or declared_names()
        for name in names:
            if not NAME.fullmatch(name):
                raise StructureError(f"invalid secret name: {name}")
        validate(args.input, names)
        key = args.age_key
        if key is not None and not (key.is_file() and key.stat().st_size):
            raise StructureError(f"Age identity is missing, empty or unreadable: {key}")
    except StructureError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(
        f"OK encrypted input STRUCTURE is valid ({len(names)} declared secrets). "
        "Not cryptographic validation: MAC, recipients and ciphertext were not verified; "
        "values were not decrypted or printed."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
