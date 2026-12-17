"""Real multipart external-log persistence; database and GitHub writes are mocked."""
import gzip
import unittest
import io
import os
from pathlib import Path
from unittest.mock import patch
import flask
import pytest
from google.protobuf import text_format
from werkzeug.datastructures import MultiDict
from cmccdb_schema.proto import dataset_pb2
from cmccdb_interface.client import edit, auxiliary as serving
from cmccdb_interface.database import datasets, auxiliary, backups


@pytest.fixture
def packet(tmp_path,monkeypatch):
    for key in ['BACKUP_DIR','TEMPORARY_DIR']:
        monkeypatch.setattr(backups,key,str(tmp_path/key))
    monkeypatch.setenv('CMCCDB_DISABLE_GITHUB_BACKUPS','true')
    d=dataset_pb2.Dataset(dataset_id='cmcc_dataset-'+'a'*32,name='External log software fixture',
        description='Synthetic ethanol controls for upload and complete log transport tests only.')
    r=d.reactions.add(reaction_id='cmcc-'+'b'*32)
    r.provenance.doi='10.1000/software-fixture';r.provenance.publication_url='https://doi.org/10.1000/software-fixture'
    r.provenance.record_created.person.name='CMCCDB Extraction Harness';r.provenance.record_created.person.email='maboyer@tamu.edu'
    r.provenance.record_created.time.value='2026-10-30T09:00:00+0000'
    c=r.inputs['fixture'].components.add(reaction_role='REACTANT');c.identifiers.add(type='NAME',value='ethanol')
    c.amount.mass.value=1;c.amount.mass.units=1
    r.outcomes.add().products.add(reaction_role='PRODUCT').identifiers.add(type='SMILES',value='CCO')
    r.provenance.reaction_metadata['extraction_log'].url='complete-log.json.gz'
    r.provenance.reaction_metadata['extraction_log'].format='json.gz'
    files={'complete-log.json.gz':gzip.compress(b'{"all_candidates":["withheld","selected"]}',mtime=0)}
    app=flask.Flask(__name__);app.register_blueprint(edit.bp);app.register_blueprint(serving.bp)
    monkeypatch.setattr(edit.authentication,'gh_get_cache_user_info',lambda:dict(username='fixture',member=True))
    return d,files,app.test_client(),tmp_path


def post(packet,files=None,backup='false'):
    d,original,client,_=packet
    fields=[('uploadFile',(io.BytesIO(text_format.MessageToBytes(d)),'fixture.pbtxt'))]
    fields += [(f'aux{i}',(io.BytesIO(body),name)) for i,(name,body) in enumerate((original if files is None else files).items())]
    return client.post('/client/api/upload?database=staging&perform_backup='+backup,data=MultiDict(fields))


def test_links_persist_and_serve_exact_bytes_without_embedding_or_github(packet,monkeypatch):
    from types import SimpleNamespace
    d,files,client,root=packet
    with patch.object(edit.manage,'add_dataset') as insert,patch.object(backups,'git_backup') as git:
        response=post(packet,backup='true')
        assert response.status_code==200,response.data
        submitted=insert.call_args.args[0]
        assert submitted.reactions[0].provenance.record_created.person.name=='CMCCDB Extraction Harness'
        data=submitted.reactions[0].provenance.reaction_metadata['extraction_log']
        assert data.WhichOneof('kind')=='url'
        assert data.url=='aux/'+d.dataset_id+'/complete-log.json.gz'
        assert all(x.WhichOneof('kind')!='bytes_value' for x in datasets.iter_data(submitted))
        assert (root/'TEMPORARY_DIR'/data.url).read_bytes()==files['complete-log.json.gz']
        monkeypatch.setattr(serving,'_fetch_reaction',lambda *args:SimpleNamespace(reaction=submitted.reactions[0],dataset_id=d.dataset_id))
        result=client.get('/client/api/auxiliary/'+d.reactions[0].reaction_id,query_string=dict(url=data.url,database='staging'))
        try:assert result.status_code==200;assert result.data==files['complete-log.json.gz']
        finally:result.close()
        git.assert_not_called()
        assert response.json['github_backup']==dict(attempted=False,succeeded=False)


def test_missing_or_unlinked_files_fail_before_database_insert(packet):
    d,files,_,_=packet
    for supplied in [{},{**files,'unlinked.json.gz':b'cannot drop me'}]:
        with patch.object(edit.manage,'add_dataset') as insert:
            result=post(packet,supplied)
            assert result.status_code==406
            insert.assert_not_called()
    before=d.SerializeToString(deterministic=True)
    with pytest.raises(ValueError):datasets.attach_auxiliary_files(d,{'../escape.gz':b'bad'})
    assert d.SerializeToString(deterministic=True)==before


def test_failed_database_insert_removes_only_new_auxiliary_directory(packet):
    d,_,_,root=packet
    with patch.object(edit.manage,'add_dataset',side_effect=ValueError('Synthetic insertion failure')):
        result=post(packet)
        assert result.status_code==406
        assert not (root/'TEMPORARY_DIR'/'aux'/d.dataset_id).exists()


def test_exact_retry_reuses_files_and_conflict_never_overwrites(packet):
    d,files,_,root=packet
    with patch.object(edit.manage,'add_dataset'):
        assert post(packet).status_code==200
        assert post(packet).status_code==200
        result=post(packet,{'complete-log.json.gz':b'different content'})
        assert result.status_code==406
        assert (root/'TEMPORARY_DIR'/'aux'/d.dataset_id/'complete-log.json.gz').read_bytes()==files['complete-log.json.gz']


def test_production_backup_sees_aux_files_before_normal_git_backup(packet,monkeypatch):
    d,files,_,root=packet
    monkeypatch.setattr(backups,'github_backups_enabled',lambda:True)
    def backup():
        assert (root/'BACKUP_DIR'/'aux'/d.dataset_id/'complete-log.json.gz').read_bytes()==files['complete-log.json.gz']
    with patch.object(edit.manage,'add_dataset'),patch.object(backups,'git_backup',side_effect=backup) as git:
        response=post(packet,backup='true')
        assert response.status_code==200,response.data
        git.assert_called_once()
        assert response.json['github_backup']==dict(attempted=True,succeeded=True)


def test_git_failure_is_reported_without_claiming_a_published_log(packet,monkeypatch):
    monkeypatch.setattr(backups,'github_backups_enabled',lambda:True)
    with patch.object(edit.manage,'add_dataset'),patch.object(backups,'git_backup',side_effect=OSError('Synthetic Git failure')):
        response=post(packet,backup='true')
        assert response.status_code==200
        assert response.json['github_backup']['attempted']
        assert not response.json['github_backup']['succeeded']
        assert 'error' in response.json['github_backup']


class ReviewReportNamespaceTests(unittest.TestCase):
    def test_review_links_are_not_auxiliary_uploads_or_rewritten(self):
        from cmccdb_schema.proto import dataset_pb2
        from cmccdb_interface.database import auxiliary,datasets
        dataset=dataset_pb2.Dataset(dataset_id='cmcc_dataset-'+'a'*32)
        reaction=dataset.reactions.add(reaction_id='cmcc-'+'b'*32)
        url='review_reports/'+dataset.dataset_id+'/bundle-123/extraction-audit.json.gz'
        reaction.provenance.reaction_metadata['extraction_log'].url=url
        reaction.provenance.reaction_metadata['auxiliary_file:xrd.csv'].url='xrd.csv'
        self.assertEqual(auxiliary.external_log_uploads(dataset,{'xrd.csv':b'q,intensity'}),{'xrd.csv':b'q,intensity'})
        datasets.attach_auxiliary_files(dataset,{'xrd.csv':b'q,intensity'})
        self.assertEqual(reaction.provenance.reaction_metadata['extraction_log'].url,url)
        self.assertEqual(reaction.provenance.reaction_metadata['auxiliary_file:xrd.csv'].url,'aux/'+dataset.dataset_id+'/xrd.csv')
        with self.assertRaisesRegex(ValueError,'must have a Data.url'):
            auxiliary.external_log_uploads(dataset,{'xrd.csv':b'q,intensity','extraction-audit.json.gz':b'not scientific aux'})

    def test_report_path_validation_does_not_allow_traversal_or_aux_fallback(self):
        from cmccdb_interface.database import auxiliary
        valid='review_reports/cmcc_dataset-'+'a'*32+'/bundle-123/log.json.gz'
        self.assertTrue(auxiliary.review_report_reference(valid))
        for path in [valid+'/../secret',valid+'?raw=1',valid.replace('/bundle-123/','//bundle-123/'),
                     valid.replace('/bundle-123/','/%2e%2e/'),valid.replace('cmcc_dataset-','bad-'),
                     '/'+valid,'file:///'+valid,valid.replace('/log.json.gz','/hidden%252Fsecret')]:
            with self.subTest(path=path):self.assertFalse(auxiliary.review_report_reference(path))
        self.assertIsNone(auxiliary._uploaded_name(valid,'cmcc_dataset-'+'a'*32,{'log.json.gz'}))


def test_scientific_external_upload_does_not_require_any_review_metadata():
    dataset=dataset_pb2.Dataset(dataset_id='cmcc_dataset-'+'a'*32)
    reaction=dataset.reactions.add(reaction_id='cmcc-'+'b'*32)
    reaction.provenance.reaction_metadata['auxiliary_file:measurement.csv'].url='measurement.csv'
    datasets.attach_auxiliary_files(dataset,{'measurement.csv':b'x,intensity\n1,2'})
    assert reaction.provenance.reaction_metadata['auxiliary_file:measurement.csv'].url=='aux/'+dataset.dataset_id+'/measurement.csv'
    assert 'extraction_log' not in reaction.provenance.reaction_metadata
    assert auxiliary.external_log_uploads(dataset,{'measurement.csv':b'x,intensity\n1,2'})=={'measurement.csv':b'x,intensity\n1,2'}
