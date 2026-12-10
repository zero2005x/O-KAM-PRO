#!/usr/bin/env python3
"""Download one member from a remote ZIP using HTTP byte ranges.

The script validates the ZIP entry CRC32 and prints the resulting SHA-256. It is
intended for large official ROM archives when only one image is needed.
"""

from __future__ import annotations

import argparse
import bz2
import hashlib
import lzma
import os
import re
import struct
import sys
import urllib.request
import zlib
from dataclasses import dataclass
from pathlib import Path


EOCD_SIGNATURE = b"PK\x05\x06"
CENTRAL_SIGNATURE = b"PK\x01\x02"
LOCAL_SIGNATURE = b"PK\x03\x04"


@dataclass(frozen=True)
class ZipEntry:
    name: str
    flags: int
    method: int
    crc32: int
    compressed_size: int
    uncompressed_size: int
    local_header_offset: int


UINT64_MAX = (1 << 64) - 1


def request_range(url: str, start: int, end: int):
    request = urllib.request.Request(
        url,
        headers={
            "Range": f"bytes={start}-{end}",
            "User-Agent": "Codex-Remote-Zip-Extractor/1.0",
        },
    )
    response = urllib.request.urlopen(request, timeout=120)
    if response.status != 206:
        response.close()
        raise RuntimeError(f"Server did not honor Range request: HTTP {response.status}")
    return response


def get_remote_size(url: str) -> int:
    with request_range(url, 0, 0) as response:
        content_range = response.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes 0-0/(\d+)", content_range)
        if not match:
            raise RuntimeError(f"Unexpected Content-Range: {content_range!r}")
        response.read()
        return int(match.group(1))


def read_range(url: str, start: int, end: int) -> bytes:
    with request_range(url, start, end) as response:
        data = response.read()
    expected = end - start + 1
    if len(data) != expected:
        raise RuntimeError(f"Short range read: expected {expected}, received {len(data)}")
    return data


def parse_zip64_extra(
    extra: bytes,
    compressed_size: int,
    uncompressed_size: int,
    local_header_offset: int,
) -> tuple[int, int, int]:
    cursor = 0
    while cursor + 4 <= len(extra):
        header_id, field_size = struct.unpack_from("<HH", extra, cursor)
        cursor += 4
        field = extra[cursor : cursor + field_size]
        cursor += field_size
        if header_id != 0x0001:
            continue

        field_cursor = 0

        def next_u64() -> int:
            nonlocal field_cursor
            if field_cursor + 8 > len(field):
                raise RuntimeError("Malformed ZIP64 extra field")
            value = struct.unpack_from("<Q", field, field_cursor)[0]
            field_cursor += 8
            return value

        if uncompressed_size == 0xFFFFFFFF:
            uncompressed_size = next_u64()
        if compressed_size == 0xFFFFFFFF:
            compressed_size = next_u64()
        if local_header_offset == 0xFFFFFFFF:
            local_header_offset = next_u64()
        break

    return compressed_size, uncompressed_size, local_header_offset


def read_central_directory(url: str, remote_size: int) -> list[ZipEntry]:
    tail_size = min(remote_size, 131_072)
    tail_start = remote_size - tail_size
    tail = read_range(url, tail_start, remote_size - 1)
    eocd_index = tail.rfind(EOCD_SIGNATURE)
    if eocd_index < 0:
        raise RuntimeError("ZIP end-of-central-directory record was not found")
    if eocd_index + 22 > len(tail):
        raise RuntimeError("Truncated ZIP end-of-central-directory record")

    (
        _signature,
        disk_number,
        central_disk,
        _entries_on_disk,
        total_entries,
        central_size,
        central_offset,
        _comment_length,
    ) = struct.unpack_from("<4s4H2IH", tail, eocd_index)

    if disk_number != 0 or central_disk != 0:
        raise RuntimeError("Multi-disk ZIP archives are not supported")
    if total_entries == 0xFFFF or central_size == 0xFFFFFFFF or central_offset == 0xFFFFFFFF:
        raise RuntimeError("ZIP64 end records are not supported by this utility")

    central = read_range(url, central_offset, central_offset + central_size - 1)
    entries: list[ZipEntry] = []
    cursor = 0
    while cursor < len(central):
        if cursor + 46 > len(central):
            raise RuntimeError("Truncated central-directory entry")
        values = struct.unpack_from("<4s6H3I5H2I", central, cursor)
        if values[0] != CENTRAL_SIGNATURE:
            raise RuntimeError(f"Unexpected central-directory signature at offset {cursor}")

        flags = values[3]
        method = values[4]
        crc32_value = values[7]
        compressed_size = values[8]
        uncompressed_size = values[9]
        name_length = values[10]
        extra_length = values[11]
        comment_length = values[12]
        local_header_offset = values[16]
        variable_start = cursor + 46
        name_bytes = central[variable_start : variable_start + name_length]
        extra_start = variable_start + name_length
        extra = central[extra_start : extra_start + extra_length]
        encoding = "utf-8" if flags & 0x0800 else "cp437"
        name = name_bytes.decode(encoding)
        compressed_size, uncompressed_size, local_header_offset = parse_zip64_extra(
            extra, compressed_size, uncompressed_size, local_header_offset
        )
        entries.append(
            ZipEntry(
                name=name,
                flags=flags,
                method=method,
                crc32=crc32_value,
                compressed_size=compressed_size,
                uncompressed_size=uncompressed_size,
                local_header_offset=local_header_offset,
            )
        )
        cursor = extra_start + extra_length + comment_length

    if len(entries) != total_entries:
        raise RuntimeError(f"Central-directory count mismatch: expected {total_entries}, read {len(entries)}")
    return entries


def get_local_data_offset(url: str, entry: ZipEntry) -> int:
    local_header = read_range(url, entry.local_header_offset, entry.local_header_offset + 29)
    values = struct.unpack("<4s5H3I2H", local_header)
    if values[0] != LOCAL_SIGNATURE:
        raise RuntimeError("Invalid local-file-header signature")
    local_method = values[3]
    name_length = values[9]
    extra_length = values[10]
    if local_method != entry.method:
        raise RuntimeError("Compression method differs between local and central headers")
    return entry.local_header_offset + 30 + name_length + extra_length


def extract_entry(url: str, entry: ZipEntry, output_path: Path) -> tuple[str, int]:
    if entry.flags & 0x0001:
        raise RuntimeError("Encrypted ZIP members are not supported")
    if entry.method not in (0, 8):
        raise RuntimeError(f"Unsupported ZIP compression method: {entry.method}")

    data_start = get_local_data_offset(url, entry)
    data_end = data_start + entry.compressed_size - 1
    output_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = output_path.with_name(output_path.name + ".part")
    digest = hashlib.sha256()
    crc32_value = 0
    written = 0
    decompressor = zlib.decompressobj(-zlib.MAX_WBITS) if entry.method == 8 else None

    try:
        with request_range(url, data_start, data_end) as response, partial_path.open("wb") as output_file:
            while True:
                compressed_chunk = response.read(1024 * 1024)
                if not compressed_chunk:
                    break
                output_chunk = (
                    decompressor.decompress(compressed_chunk) if decompressor else compressed_chunk
                )
                if output_chunk:
                    output_file.write(output_chunk)
                    digest.update(output_chunk)
                    crc32_value = zlib.crc32(output_chunk, crc32_value)
                    written += len(output_chunk)

            if decompressor:
                output_chunk = decompressor.flush()
                if output_chunk:
                    output_file.write(output_chunk)
                    digest.update(output_chunk)
                    crc32_value = zlib.crc32(output_chunk, crc32_value)
                    written += len(output_chunk)

        if written != entry.uncompressed_size:
            raise RuntimeError(
                f"Extracted size mismatch: expected {entry.uncompressed_size}, wrote {written}"
            )
        if (crc32_value & 0xFFFFFFFF) != entry.crc32:
            raise RuntimeError(
                f"CRC32 mismatch: expected {entry.crc32:08x}, got {crc32_value & 0xFFFFFFFF:08x}"
            )
        os.replace(partial_path, output_path)
    except Exception:
        partial_path.unlink(missing_ok=True)
        raise

    return digest.hexdigest(), written


def decode_varint(data: bytes, cursor: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while cursor < len(data) and shift < 70:
        byte = data[cursor]
        cursor += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, cursor
        shift += 7
    raise RuntimeError("Malformed protobuf varint")


def parse_protobuf(data: bytes) -> dict[int, list[tuple[int, int | bytes]]]:
    fields: dict[int, list[tuple[int, int | bytes]]] = {}
    cursor = 0
    while cursor < len(data):
        key, cursor = decode_varint(data, cursor)
        field_number = key >> 3
        wire_type = key & 0x07
        if field_number == 0:
            raise RuntimeError("Invalid protobuf field number 0")
        if wire_type == 0:
            value, cursor = decode_varint(data, cursor)
        elif wire_type == 1:
            if cursor + 8 > len(data):
                raise RuntimeError("Truncated protobuf fixed64 field")
            value = struct.unpack_from("<Q", data, cursor)[0]
            cursor += 8
        elif wire_type == 2:
            length, cursor = decode_varint(data, cursor)
            if cursor + length > len(data):
                raise RuntimeError("Truncated protobuf length-delimited field")
            value = data[cursor : cursor + length]
            cursor += length
        elif wire_type == 5:
            if cursor + 4 > len(data):
                raise RuntimeError("Truncated protobuf fixed32 field")
            value = struct.unpack_from("<I", data, cursor)[0]
            cursor += 4
        else:
            raise RuntimeError(f"Unsupported protobuf wire type: {wire_type}")
        fields.setdefault(field_number, []).append((wire_type, value))
    return fields


def protobuf_varint(
    fields: dict[int, list[tuple[int, int | bytes]]], field_number: int, default: int | None = None
) -> int:
    values = fields.get(field_number, [])
    if not values:
        if default is None:
            raise RuntimeError(f"Missing protobuf varint field {field_number}")
        return default
    wire_type, value = values[-1]
    if wire_type != 0 or not isinstance(value, int):
        raise RuntimeError(f"Protobuf field {field_number} is not a varint")
    return value


def protobuf_bytes(
    fields: dict[int, list[tuple[int, int | bytes]]], field_number: int
) -> list[bytes]:
    result: list[bytes] = []
    for wire_type, value in fields.get(field_number, []):
        if wire_type != 2 or not isinstance(value, bytes):
            raise RuntimeError(f"Protobuf field {field_number} is not length-delimited")
        result.append(value)
    return result


def parse_extent(data: bytes) -> tuple[int, int]:
    fields = parse_protobuf(data)
    return protobuf_varint(fields, 1), protobuf_varint(fields, 2)


@dataclass(frozen=True)
class PayloadOperation:
    operation_type: int
    data_offset: int
    data_length: int
    destination_extents: tuple[tuple[int, int], ...]
    data_sha256: bytes | None


def parse_payload_operation(data: bytes) -> PayloadOperation:
    fields = parse_protobuf(data)
    data_hashes = protobuf_bytes(fields, 8)
    return PayloadOperation(
        operation_type=protobuf_varint(fields, 1),
        data_offset=protobuf_varint(fields, 2, 0),
        data_length=protobuf_varint(fields, 3, 0),
        destination_extents=tuple(parse_extent(item) for item in protobuf_bytes(fields, 6)),
        data_sha256=data_hashes[-1] if data_hashes else None,
    )


def write_operation_data(
    output_file, data: bytes, extents: tuple[tuple[int, int], ...], block_size: int
) -> None:
    destination_capacity = sum(num_blocks * block_size for _, num_blocks in extents)
    if len(data) > destination_capacity:
        raise RuntimeError(
            f"Operation output exceeds destination extents: {len(data)} > {destination_capacity}"
        )
    data_cursor = 0
    for start_block, num_blocks in extents:
        extent_size = num_blocks * block_size
        extent_data = data[data_cursor : data_cursor + extent_size]
        if start_block != UINT64_MAX and extent_data:
            output_file.seek(start_block * block_size)
            output_file.write(extent_data)
        data_cursor += extent_size
    if data_cursor < len(data):
        raise RuntimeError("Destination extents did not consume all operation data")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def extract_payload_partition(
    url: str,
    payload_entry: ZipEntry,
    partition_name: str,
    output_path: Path,
    payload_data_cache: Path | None = None,
    verify_partition_file: Path | None = None,
) -> tuple[str, int, bytes]:
    if payload_entry.method != 0:
        raise RuntimeError("Remote payload extraction requires payload.bin to be stored without ZIP compression")

    payload_start = get_local_data_offset(url, payload_entry)
    payload_header = read_range(url, payload_start, payload_start + 23)
    if payload_header[:4] != b"CrAU":
        raise RuntimeError("payload.bin does not start with the CrAU magic")
    major_version = struct.unpack_from(">Q", payload_header, 4)[0]
    manifest_size = struct.unpack_from(">Q", payload_header, 12)[0]
    metadata_signature_size = struct.unpack_from(">I", payload_header, 20)[0]
    if major_version != 2:
        raise RuntimeError(f"Unsupported payload major version: {major_version}")

    manifest_start = payload_start + 24
    manifest = read_range(url, manifest_start, manifest_start + manifest_size - 1)
    manifest_fields = parse_protobuf(manifest)
    block_size = protobuf_varint(manifest_fields, 3, 4096)
    minor_version = protobuf_varint(manifest_fields, 12, 0)
    if minor_version != 0:
        raise RuntimeError(
            f"Payload is differential (minor version {minor_version}); source-free extraction is unsafe"
        )

    selected_partition = None
    available_names: list[str] = []
    for partition_data in protobuf_bytes(manifest_fields, 13):
        partition_fields = parse_protobuf(partition_data)
        names = protobuf_bytes(partition_fields, 1)
        if not names:
            continue
        name = names[-1].decode("utf-8")
        available_names.append(name)
        if name == partition_name:
            selected_partition = partition_fields

    if selected_partition is None:
        raise RuntimeError(
            f"Partition {partition_name!r} not present. Available: {', '.join(available_names)}"
        )

    partition_info_values = protobuf_bytes(selected_partition, 7)
    if not partition_info_values:
        raise RuntimeError("Selected partition has no new_partition_info")
    partition_info = parse_protobuf(partition_info_values[-1])
    partition_size = protobuf_varint(partition_info, 1)
    partition_hash_values = protobuf_bytes(partition_info, 2)
    expected_partition_hash = partition_hash_values[-1] if partition_hash_values else b""
    operations = [parse_payload_operation(item) for item in protobuf_bytes(selected_partition, 8)]
    payload_data_start = payload_start + 24 + manifest_size + metadata_signature_size

    if verify_partition_file is not None:
        actual_size = verify_partition_file.stat().st_size
        if actual_size != partition_size:
            raise RuntimeError(
                f"Partition file size mismatch: expected {partition_size}, got {actual_size}"
            )
        actual_hash_hex = sha256_file(verify_partition_file)
        if expected_partition_hash and bytes.fromhex(actual_hash_hex) != expected_partition_hash:
            raise RuntimeError(
                f"Partition file SHA-256 mismatch: expected {expected_partition_hash.hex()}, "
                f"got {actual_hash_hex}"
            )
        print(f"Verified partition file: {verify_partition_file.resolve()}", flush=True)
        return actual_hash_hex, partition_size, expected_partition_hash

    operation_blobs: dict[int, bytes] = {}
    indexed_data_operations = sorted(
        (
            (index, operation)
            for index, operation in enumerate(operations)
            if operation.data_length > 0
        ),
        key=lambda item: item[1].data_offset,
    )
    groups: list[list[tuple[int, PayloadOperation]]] = []
    for indexed_operation in indexed_data_operations:
        if not groups:
            groups.append([indexed_operation])
            continue
        previous_operation = groups[-1][-1][1]
        previous_end = previous_operation.data_offset + previous_operation.data_length
        if indexed_operation[1].data_offset == previous_end:
            groups[-1].append(indexed_operation)
        else:
            groups.append([indexed_operation])

    total_blob_size = sum(operation.data_length for _, operation in indexed_data_operations)
    print(
        f"Payload metadata: block_size={block_size}, operations={len(operations)}, "
        f"data_groups={len(groups)}, data_bytes={total_blob_size}",
        flush=True,
    )
    for group_index, group in enumerate(groups, start=1):
        group_start = group[0][1].data_offset
        last_operation = group[-1][1]
        group_end = last_operation.data_offset + last_operation.data_length
        print(
            f"Downloading contiguous data group {group_index}/{len(groups)}: "
            f"{group_end - group_start} bytes",
            flush=True,
        )
        absolute_start = payload_data_start + group_start
        absolute_end = payload_data_start + group_end - 1
        print(f"Official ZIP byte range: {absolute_start}-{absolute_end}", flush=True)
        if payload_data_cache is not None:
            if len(groups) != 1:
                raise RuntimeError("--payload-data-cache currently requires exactly one data group")
            group_data = payload_data_cache.read_bytes()
            expected_group_size = group_end - group_start
            if len(group_data) != expected_group_size:
                raise RuntimeError(
                    f"Payload data cache size mismatch: expected {expected_group_size}, "
                    f"got {len(group_data)}"
                )
            print(f"Using payload data cache: {payload_data_cache.resolve()}", flush=True)
        else:
            group_data = read_range(url, absolute_start, absolute_end)
        for operation_index, operation in group:
            relative_start = operation.data_offset - group_start
            operation_blobs[operation_index] = group_data[
                relative_start : relative_start + operation.data_length
            ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = output_path.with_name(output_path.name + ".part")
    operation_names = {0: "REPLACE", 1: "REPLACE_BZ", 6: "ZERO", 7: "DISCARD", 8: "REPLACE_XZ"}
    try:
        with partial_path.open("w+b") as output_file:
            output_file.truncate(partition_size)
            for zero_based_index, operation in enumerate(operations):
                index = zero_based_index + 1
                operation_name = operation_names.get(operation.operation_type)
                if operation_name is None:
                    raise RuntimeError(
                        f"Unsupported full-payload operation type {operation.operation_type} at operation {index}"
                    )
                print(
                    f"Operation {index}/{len(operations)}: {operation_name}, "
                    f"blob={operation.data_length} bytes",
                    flush=True,
                )
                if operation.operation_type in (6, 7):
                    continue
                if operation.data_length == 0:
                    raise RuntimeError(f"Operation {index} has no data blob")
                blob = operation_blobs[zero_based_index]
                if operation.data_sha256 and hashlib.sha256(blob).digest() != operation.data_sha256:
                    raise RuntimeError(f"Operation {index} data SHA-256 mismatch")
                if operation.operation_type == 0:
                    operation_data = blob
                elif operation.operation_type == 1:
                    operation_data = bz2.decompress(blob)
                else:
                    operation_data = lzma.decompress(blob)
                write_operation_data(
                    output_file, operation_data, operation.destination_extents, block_size
                )

        actual_hash_hex = sha256_file(partial_path)
        actual_hash = bytes.fromhex(actual_hash_hex)
        if expected_partition_hash and actual_hash != expected_partition_hash:
            raise RuntimeError(
                f"Final partition SHA-256 mismatch: expected {expected_partition_hash.hex()}, "
                f"got {actual_hash_hex}"
            )
        os.replace(partial_path, output_path)
    except Exception:
        partial_path.unlink(missing_ok=True)
        raise

    return actual_hash_hex, partition_size, expected_partition_hash


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--member-regex")
    selection.add_argument("--list-regex")
    selection.add_argument("--payload-partition")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--payload-data-cache", type=Path)
    parser.add_argument("--verify-partition-file", type=Path)
    args = parser.parse_args()

    remote_size = get_remote_size(args.url)
    print(f"Remote ZIP size: {remote_size} bytes")
    entries = read_central_directory(args.url, remote_size)
    if args.list_regex:
        list_pattern = re.compile(args.list_regex, re.IGNORECASE)
        matches = [entry for entry in entries if list_pattern.search(entry.name)]
        for entry in matches:
            print(
                f"{entry.name}\tmethod={entry.method}\tcompressed={entry.compressed_size}"
                f"\tuncompressed={entry.uncompressed_size}\toffset={entry.local_header_offset}"
            )
        print(f"Matching entries: {len(matches)}")
        return 0

    if args.payload_partition:
        if args.output is None and args.verify_partition_file is None:
            parser.error("--output or --verify-partition-file is required with --payload-partition")
        payload_matches = [entry for entry in entries if entry.name == "payload.bin"]
        if len(payload_matches) != 1:
            raise RuntimeError(f"Expected one payload.bin member, found {len(payload_matches)}")
        destination_path = args.output or args.verify_partition_file
        sha256, size, expected_hash = extract_payload_partition(
            args.url,
            payload_matches[0],
            args.payload_partition,
            destination_path,
            args.payload_data_cache,
            args.verify_partition_file,
        )
        print(f"Partition: {args.payload_partition}")
        if args.output is not None:
            print(f"Saved: {args.output.resolve()}")
        print(f"Verified size: {size} bytes")
        print(f"Manifest SHA-256: {expected_hash.hex() if expected_hash else '(not provided)'}")
        print(f"SHA-256: {sha256}")
        return 0

    if args.output is None:
        parser.error("--output is required with --member-regex")
    member_pattern = re.compile(args.member_regex, re.IGNORECASE)
    matches = [entry for entry in entries if member_pattern.search(entry.name)]
    if len(matches) != 1:
        names = "\n".join(f"  {entry.name}" for entry in matches) or "  (none)"
        raise RuntimeError(f"Expected exactly one matching member, found {len(matches)}:\n{names}")

    entry = matches[0]
    print(f"Member: {entry.name}")
    print(f"Compression method: {entry.method}")
    print(f"Compressed size: {entry.compressed_size} bytes")
    print(f"Uncompressed size: {entry.uncompressed_size} bytes")
    print(f"Expected CRC32: {entry.crc32:08x}")
    sha256, written = extract_entry(args.url, entry, args.output)
    print(f"Saved: {args.output.resolve()}")
    print(f"Verified size: {written} bytes")
    print(f"SHA-256: {sha256}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
