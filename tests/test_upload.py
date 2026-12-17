"""Multipart upload tests with real protobuf parsing and an isolated filesystem."""
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

import flask
from google.protobuf import text_format
from werkzeug.datastructures import MultiDict, FileStorage
from cmccdb_schema.proto import dataset_pb2
from cmccdb_interface.client import edit
from cmccdb_interface.database import auxiliary, datasets


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.backup = self.root / "backup"
        self.temporary = self.root / "temporary"
        for key, value in [("BACKUP_DIR", str(self.backup)), ("TEMPORARY_DIR", str(self.temporary))]:
            patcher = patch.object(edit.backups, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target, value in [("authentication.gh_get_cache_user_info", {"username": "tester", "member": True}),
                              ("manage.add_dataset", None), ("backups.git_backup", None)]:
            patcher = patch("cmccdb_interface.client.edit." + target, return_value=value)
            mock = patcher.start()
            self.addCleanup(patcher.stop)
            if target.startswith("authentication"):
                self.auth = mock
            elif target.startswith("manage"):
                self.insert = mock
            else:
                self.git_backup = mock
        self.app = flask.Flask(__name__)
        self.app.register_blueprint(edit.bp)
        self.client = self.app.test_client()
        environment = patch.dict(os.environ, {
            "CMCCDB_SOURCE_WORKBOOK_DIR": str(self.root / "source-workbooks"),
            "CMCCDB_DEV_BACKEND": "false", "CMCCDB_DEV_FRONTEND": "false",
            "CMCCDB_DISABLE_GITHUB_BACKUPS": "false",
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.token = "a" * 32
        self.dataset = dataset_pb2.Dataset(dataset_id="cmcc_dataset-" + self.token, name="Upload fixture")
        self.reaction = self.dataset.reactions.add(reaction_id="cmcc-" + "b" * 32)
        created = self.reaction.provenance.record_created
        created.time.value = "2026-10-08T00:00:00+0000"
        created.person.name = "Upload fixture"
        created.person.email = "fixture@example.invalid"
        self.component = self.reaction.inputs["input"].components.add(reaction_role="REACTANT")
        self.component.identifiers.add(type="NAME", value="Fixture input")
        self.component.amount.mass.value = 1
        self.component.amount.mass.units = self.component.amount.mass.GRAM
        outcome = self.reaction.outcomes.add()
        self.product = outcome.products.add(reaction_role="PRODUCT")
        self.product.identifiers.add(type="NAME", value="Fixture product")
        self.analysis = outcome.analyses["spectrum"]
        self.analysis.type = self.analysis.XAS
        self.aux_dir = Path("aux") / self.dataset.dataset_id

    def external_plot(self):
        # Explicitly request external file storage for the URL and retry tests.
        self.analysis.data["image"].url = self.token + "_plot.png"
        self.reaction.provenance.reaction_metadata["auxiliary_file:plot.png"].url = "plot.png"

    def post(self, attachments=(), dataset=None, serialized=False, query=None):
        dataset = dataset if dataset is not None else self.dataset
        body = dataset.SerializeToString() if serialized else text_format.MessageToString(dataset).encode()
        parts = [("uploadFile", (io.BytesIO(body), "fixture.pb" if serialized else "fixture.pbtxt"))]
        parts += [(key, (io.BytesIO(body), name)) for key, name, body in attachments]
        return self.client.post("/client/api/upload", data=MultiDict(parts),
                                query_string=query or {"database": "staging", "perform_backup": "false"})

    def test_spreadsheet_style_link_is_rewritten_before_database_insert(self):
        self.external_plot()
        response = self.post([("auxFile0", "plot.png", b"PNG contents")])
        self.assertEqual(response.status_code, 200)
        submitted = self.insert.call_args.args[0]
        url = submitted.reactions[0].outcomes[0].analyses["spectrum"].data["image"].url
        self.assertEqual(url, str(self.aux_dir / "plot.png"))
        self.assertEqual((self.temporary / url).read_bytes(), b"PNG contents")
        self.assertEqual(self.insert.call_args.kwargs, {"database_name": "staging"})
        restored = dataset_pb2.Dataset()
        text_format.Parse((self.temporary / self.aux_dir / ".dataset.pbtxt").read_text(), restored)
        self.assertEqual(restored, submitted)
        self.git_backup.assert_not_called()

    def test_ordinary_plot_is_embedded_without_external_file_metadata(self):
        self.analysis.data["image"].url = self.token + "_plot.png"
        response = self.post([("auxFile0", "plot.png", b"PNG contents")])
        self.assertEqual(response.status_code, 200, response.data)
        reaction = self.insert.call_args.args[0].reactions[0]
        self.assertEqual(reaction.outcomes[0].analyses["spectrum"].data["image"].bytes_value, b"PNG contents")
        self.assertEqual(reaction.provenance.reaction_metadata["attachment:plot.png"].bytes_value, b"PNG contents")
        self.assertFalse((self.temporary / "aux").exists())

    def test_binary_protobuf_upload_and_no_attachments(self):
        response = self.post(serialized=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.insert.call_args.args[0], self.dataset)
        self.assertFalse((self.temporary / "aux").exists())

    def test_all_nested_data_fields_and_encoded_filenames(self):
        self.external_plot()
        self.component.features["plot"].url = "plot.png"
        self.product.features["plot"].url = "images/plot.png"
        self.reaction.setup.automation_code["script"].url = self.token + "_script.py"
        self.reaction.observations.add().image.url = self.token + "_plot.png"
        self.reaction.provenance.reaction_metadata["raw"].url = "raw%20%23%3F.csv"
        self.reaction.provenance.reaction_metadata["external"].url = "https://example.org/plot.png"
        response = self.post([("auxFile0", "plot.png", b"png"), ("auxFile1", "script.py", b"code"),
                              ("auxFile2", "raw #?.csv", b"csv")])
        self.assertEqual(response.status_code, 200)
        submitted = self.insert.call_args.args[0]
        urls = [data.url for data in auxiliary._data_messages(submitted) if data.WhichOneof("kind") == "url"]
        self.assertEqual(urls.count(str(self.aux_dir / "plot.png")), 5)
        self.assertIn(str(self.aux_dir / "script.py"), urls)
        self.assertIn(str(self.aux_dir / quote("raw #?.csv", safe="")), urls)
        self.assertIn("https://example.org/plot.png", urls)

    def test_backup_flag_selects_persistent_or_temporary_storage(self):
        self.external_plot()
        response = self.post([("auxFile0", "plot.png", b"png")], query={"perform_backup": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue((self.backup / self.aux_dir / "plot.png").is_file())
        self.git_backup.assert_called_once()
        self.assertFalse(self.temporary.exists())

    def test_no_files_remain_after_failed_database_insert(self):
        self.external_plot()
        self.insert.side_effect = RuntimeError("Database unavailable")
        response = self.post([("auxFile0", "plot.png", b"png")])
        self.assertEqual(response.status_code, 406)
        self.insert.assert_called_once()
        self.assertIn("Database unavailable", response.json["message"])
        self.assertFalse((self.temporary / self.aux_dir).exists())

    def test_existing_submission_is_never_overwritten(self):
        self.external_plot()
        self.assertEqual(self.post([("auxFile0", "plot.png", b"first")]).status_code, 200)
        self.assertEqual(self.post([("auxFile0", "plot.png", b"second")]).status_code, 406)
        self.assertEqual((self.temporary / self.aux_dir / "plot.png").read_bytes(), b"first")
        self.insert.assert_called_once()

    def test_unreferenced_attachment_is_rejected(self):
        self.external_plot()
        response = self.post([("auxFile0", "plot.png", b"png"), ("auxFile1", "unlinked.png", b"png")])
        self.assertEqual(response.status_code, 406)
        self.assertIn("Data.url", response.json["message"])
        self.assertIn("unlinked.png", response.json["message"])
        self.insert.assert_not_called()
        self.assertFalse((self.temporary / "aux").exists())

    def test_authentication_and_primary_membership_are_preserved(self):
        self.auth.return_value = None
        self.assertEqual(self.post().status_code, 406)
        self.auth.return_value = {"username": "tester", "member": False}
        self.assertEqual(self.post(query={"database": "cmcc"}).status_code, 406)
        self.insert.assert_not_called()
        self.assertEqual(self.post(query={"database": "staging"}).status_code, 200)

    def test_count_and_size_limits_are_enforced_before_processing(self):
        limit = auxiliary.MAX_AUXILIARY_FILES
        response = self.post([("auxFiles", f"file{i}.png", b"png") for i in range(limit + 1)])
        self.assertEqual(response.status_code, 406)
        self.assertIn(f"at most {limit}", response.json["message"])
        response = self.post([("auxFile0", "plot.png", b"p" * (auxiliary.MAX_FILE_BYTES + 1))])
        self.assertEqual(response.status_code, 406)
        self.assertIn("5 MB", response.json["message"])
        response = self.client.post("/client/api/upload", data={
            "uploadFile": (io.BytesIO(b"p" * (auxiliary.MAX_FILE_BYTES + 1)), "dataset.pbtxt")})
        self.assertEqual(response.status_code, 406)
        self.insert.assert_not_called()
        self.assertFalse(self.temporary.exists())

    def test_exact_file_size_limit_is_allowed(self):
        storage = FileStorage(stream=io.BytesIO(b"p" * auxiliary.MAX_FILE_BYTES), filename="plot.png")
        self.assertEqual(len(auxiliary.read_upload(storage)), auxiliary.MAX_FILE_BYTES)

    def test_bad_filenames_and_duplicates_are_rejected(self):
        # A quoted multipart filename needs two backslashes to deliver one.
        with self.assertRaisesRegex(ValueError, "plain filenames"):
            auxiliary.collect_uploads([FileStorage(stream=io.BytesIO(b"png"), filename=r"folder\plot.png")])
        for name in ["../plot.png", "folder/plot.png", r"folder\\plot.png", ".hidden", "C:plot.png"]:
            with self.subTest(name=name):
                response = self.post([("auxFile0", name, b"png")])
                self.assertEqual(response.status_code, 406)
                self.assertIn("plain filenames", response.json["message"])
        response = self.post([("auxFile0", "plot.png", b"one"), ("auxFile1", "plot.png", b"two")])
        self.assertEqual(response.status_code, 406)
        self.assertIn("Duplicate", response.json["message"])
        self.insert.assert_not_called()

    def test_missing_dataset_and_unsupported_dataset_format(self):
        self.assertEqual(self.client.post("/client/api/upload").status_code, 406)
        self.assertEqual(self.client.post("/client/api/upload", data={
            "uploadFile": (io.BytesIO(b"not a dataset"), "data.exe")}).status_code, 406)
        self.insert.assert_not_called()


if __name__ == "__main__":
    unittest.main()
