"""External log snapshots must recover real bytes, reject corruption and never overwrite."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import pytest
from cmccdb_schema.proto import reaction_pb2
from cmccdb_interface.database import snapshots, backups


@pytest.fixture
def storage(tmp_path,monkeypatch):
    source=tmp_path/'storage';source.mkdir()
    monkeypatch.setattr(backups,'BACKUP_DIR',str(source))
    monkeypatch.setattr(backups,'TEMPORARY_DIR',str(tmp_path/'temporary'))
    monkeypatch.delenv('CMCCDB_AUXILIARY_DIR',raising=False)
    dataset='cmcc_dataset-'+'a'*32;url='aux/'+dataset+'/complete-log.json.gz'
    file=source/url;file.parent.mkdir(parents=True);file.write_bytes(b'complete immutable log')
    reaction=reaction_pb2.Reaction(reaction_id='cmcc-'+'b'*32)
    reaction.provenance.reaction_metadata['extraction_log'].url=url
    connection=SimpleNamespace(scalar=lambda stmt:True,execute=lambda stmt:[(dataset,reaction.SerializeToString())])
    archive=tmp_path/'snapshot';archive.mkdir()
    return source,file,reaction,connection,archive


def test_capture_and_restore_when_original_file_is_missing(storage):
    source,file,reaction,connection,archive=storage
    items=snapshots._capture_external_files(connection,archive)
    assert len(items)==1
    original=file.read_bytes();file.unlink()
    assert snapshots._restore_external_files(archive,items)==1
    assert file.read_bytes()==original
    assert snapshots._restore_external_files(archive,items)==1
    assert items[0]['file'] in snapshots._zip_members(dict(auxiliary_files=items))


def test_missing_file_blocks_snapshot(storage):
    _,file,_,connection,archive=storage;file.unlink()
    with pytest.raises(ValueError,match='missing/ambiguous'):
        snapshots._capture_external_files(connection,archive)


def test_corrupt_archive_and_conflicting_existing_file_are_refused(storage):
    _,file,_,connection,archive=storage
    items=snapshots._capture_external_files(connection,archive)
    file.write_bytes(b'newer version must not be overwritten')
    with pytest.raises(ValueError,match='conflicts'):
        snapshots._restore_external_files(archive,items)
    assert file.read_bytes()==b'newer version must not be overwritten'
    (archive/items[0]['file']).write_bytes(b'corrupt archive')
    with pytest.raises(ValueError,match='checksum'):
        snapshots._restore_external_files(archive,items)


def test_snapshot_path_traversal_is_rejected(storage):
    *_,archive=storage
    item=dict(file='../escape',bytes=0,sha256=hashlib.sha256(b'').hexdigest())
    with pytest.raises(ValueError,match='Invalid'):
        snapshots._snapshot_auxiliary_path(archive,item)
