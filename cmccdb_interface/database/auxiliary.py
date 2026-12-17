"""Persist multipart attachments and bind them to the dataset's Data.url fields."""

from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import re
import shutil
from urllib.parse import quote, unquote, urlsplit

from google.protobuf import text_format
from cmccdb_schema.proto import dataset_pb2

from . import backups
from .upload_limits import MAX_AUXILIARY_FILES, MAX_FILE_BYTES, check_auxiliary_count, check_upload_budget



def read_upload(file):
    """Enforce the per-file limit even when the browser is bypassed."""
    body = file.read(MAX_FILE_BYTES + 1)
    if len(body) > MAX_FILE_BYTES:
        raise ValueError(f'"{file.filename}" exceeds the 5 MB file size limit')
    return body


def collect_uploads(files):
    check_auxiliary_count(len(files))
    uploads = {}
    for file in files:
        name = file.filename or ""
        if (not name or name.startswith(".") or "/" in name or "\\" in name
                or ":" in name or any(ord(char) < 32 for char in name)
                or len(name.encode("utf-8")) > 255):
            raise ValueError("Auxiliary files must have plain filenames without directory paths")
        if name in uploads:
            raise ValueError(f'Duplicate auxiliary filename: "{name}"')
        uploads[name] = read_upload(file)
        check_upload_budget(0, uploads)
    return uploads


def _data_messages(message):
    if message.DESCRIPTOR.full_name == "cmccdb.Data":
        yield message
        return
    for field, value in message.ListFields():
        if field.message_type is None:
            continue
        if field.message_type.GetOptions().map_entry:
            for item in value.values():
                if hasattr(item, "ListFields"):
                    yield from _data_messages(item)
        elif field.label == field.LABEL_REPEATED:
            for item in value:
                yield from _data_messages(item)
        else:
            yield from _data_messages(value)


def review_report_reference(url):
    """A repository report link is a distinct namespace, never an aux upload."""
    try:parts=urlsplit(url);path=unquote(parts.path)
    except ValueError:return False
    if parts.scheme or parts.netloc or parts.query or parts.fragment:return False
    relative=PurePosixPath(path)
    return (len(relative.parts)>=4 and relative.parts[0]=='review_reports' and
        '/'.join(relative.parts)==path and
        re.fullmatch(r'cmcc_dataset-[0-9a-f]{32}',relative.parts[1]) is not None and
        all(not part.startswith('.') and re.fullmatch(r'[A-Za-z0-9_.-]+',part)
            for part in relative.parts[2:]))


def _uploaded_name(url, dataset_id, names):
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    path = unquote(parts.path)
    if parts.scheme or parts.netloc or not path or path.startswith("/") or "\\" in path:
        return None
    relative = PurePosixPath(path)
    if any(part.startswith(".") for part in relative.parts):
        return None
    # Spreadsheet construction prefixes url(filename) with the dataset UUID.
    if relative.parts[0]=='review_reports':return None
    name = relative.name
    token = dataset_id.removeprefix("cmcc_dataset-")
    if name in names:
        return name
    if token and name.startswith(token + "_") and name[len(token) + 1:] in names:
        return name[len(token) + 1:]
    return None


def uses_external_log(dataset):
    # Modern scientific attachments are independent of legacy extraction logs.
    return any("extraction_log" in reaction.provenance.reaction_metadata or
               any(key.startswith('auxiliary_file:') for key in reaction.provenance.reaction_metadata)
               for reaction in dataset.reactions)


def external_log_uploads(dataset, uploads):
    """Opt in only through the harness's explicit log field; old uploads keep bytes."""
    if not uses_external_log(dataset):
        return {}
    linked = set()
    legacy_log=any("extraction_log" in r.provenance.reaction_metadata for r in dataset.reactions)
    for reaction in dataset.reactions if legacy_log else []:
        log = reaction.provenance.reaction_metadata.get("extraction_log")
        if log is None or log.WhichOneof("kind") != "url" or not log.url:
            raise ValueError("Each extracted reaction requires a complete extraction_log URL")
    for data in _data_messages(dataset):
        if data.WhichOneof("kind") != "url":
            continue
        parts = urlsplit(data.url)
        if parts.scheme or parts.netloc:
            continue
        if review_report_reference(data.url):continue
        name = _uploaded_name(data.url, dataset.dataset_id, uploads)
        if name is None or parts.query or parts.fragment:
            raise ValueError("Missing auxiliary file for local reference: " + data.url)
        linked.add(name)
    if linked != set(uploads):
        raise ValueError("Every external auxiliary upload must have a Data.url reference: " +
                         ", ".join(sorted(set(uploads) - linked)))
    return dict(uploads)


def bind_external_log(dataset, uploads):
    """Check the full packet before rewriting any link; never embed the file bytes."""
    external_log_uploads(dataset, uploads)
    if not re.fullmatch(r"cmcc_dataset-[0-9a-f]{32}", dataset.dataset_id):
        raise ValueError("External extraction logs require a valid dataset ID")
    for data in _data_messages(dataset):
        if data.WhichOneof("kind") == "url":
            name = _uploaded_name(data.url, dataset.dataset_id, uploads)
            if name:
                data.url = f"aux/{dataset.dataset_id}/{quote(name, safe='')}"


@contextmanager
def saved_uploads(dataset, uploads, perform_backup):
    """Create a dataset-scoped directory; remove it if database insertion fails."""
    if not uploads:
        yield
        return
    if not re.fullmatch(r"[A-Za-z0-9_-]+", dataset.dataset_id):
        raise ValueError("A dataset ID is required to store auxiliary files")
    references = []
    linked_names = set()
    for data in _data_messages(dataset):
        if data.WhichOneof("kind") == "url":
            name = _uploaded_name(data.url, dataset.dataset_id, uploads)
            if name:
                references.append((data, name))
                linked_names.add(name)
    unlinked = uploads.keys() - linked_names
    if unlinked:
        raise ValueError("Auxiliary files must be referenced by a Data.url in the dataset: "
                         + ", ".join(sorted(unlinked))
                         + ". In a spreadsheet, use url(filename) in the appropriate data field.")

    root = Path(backups.BACKUP_DIR if perform_backup else backups.TEMPORARY_DIR) / "aux"
    root.mkdir(parents=True, exist_ok=True)
    directory = root / dataset.dataset_id
    # Never overwrite files belonging to an earlier submission of the same dataset.
    if directory.exists():
        # A crashed batch may have committed before its receipt. Reuse only
        # byte-identical files and the exact same complete Dataset message.
        if directory.is_symlink() or any(path.is_symlink() for path in directory.iterdir()):
            raise ValueError("Existing auxiliary directory contains a symlink")
        expected_files = set(uploads) | {".dataset.pbtxt"}
        for data, name in references:
            data.url = f"aux/{dataset.dataset_id}/{quote(name, safe='')}"
        old = dataset_pb2.Dataset()
        record = directory / ".dataset.pbtxt"
        if record.is_file():
            text_format.Parse(record.read_text(encoding="utf-8"), old)
        else:
            # File-only SQL snapshot restoration has no submission receipt;
            # identical assets may be reused while SQL checks record identity.
            expected_files.remove(".dataset.pbtxt")
            old.CopyFrom(dataset)
        if (set(path.name for path in directory.iterdir()) != expected_files or old != dataset or
                any((directory / name).read_bytes() != body for name,body in uploads.items())):
            raise ValueError("Existing auxiliary files conflict with this dataset; no files were overwritten")
        yield
        return
    directory.mkdir()
    try:
        for name, body in uploads.items():
            (directory / name).write_bytes(body)
        for data, name in references:
            data.url = f"aux/{dataset.dataset_id}/{quote(name, safe='')}"
        # Keep a restorable copy with the same file references as the database.
        (directory / ".dataset.pbtxt").write_text(text_format.MessageToString(dataset), encoding="utf-8")
        yield
    except BaseException:
        shutil.rmtree(directory)
        raise
