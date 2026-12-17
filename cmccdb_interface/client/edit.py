# Copyright 2020 Open Reaction Database Project Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Query web interface to the Open Reaction Database in Postgres.

The client is stateless. Full information is in the URL so results can be
linked. Query parameters are communicated in URL GET params:

  component=<pattern;source;(exact|substructure|similarity|smarts)>

    The second token specifies whether the predicate should match an input or
    an output.

    The last token specifies the matching criterion. The default is "exact".
    The pattern is a SMILES string, unless the token is "smarts" in which case
    the pattern is a SMARTS string.

    Component may be repeated any number of times.

  reaction_ids=<ids>

  reaction_smarts=<smarts>

These query types are mutually exclusive. All query parameters are assumed to
be URL-encoded.
"""

# pylint: disable=too-many-locals

import os
import flask
import urllib
from ..database import manage, datasets, backups

from . import handlers, authentication

bp = flask.Blueprint("edit", __name__, url_prefix="/client", template_folder=".")

WEB_UPLOADER_NAME = "Web Uploader"
WEB_UPLOADER_EMAIL = "maboyer@tamu.edu"
WEB_UPLOADER_ENV_NAME = "CMCCDB_UPLOADER_NAME"
WEB_UPLOADER_ENV_EMAIL = "CMCCDB_UPLOADER_EMAIL"
def get_uploader_info():
    name = flask.request.args.get("name")
    username = flask.request.args.get("username")
    email = flask.request.args.get("email")

    if name is None:
        if username is not None and " " in username:
            name = username
        else:
            name = os.environ.get(WEB_UPLOADER_ENV_NAME, WEB_UPLOADER_NAME)
    if email is None:
        email = os.environ.get(WEB_UPLOADER_ENV_EMAIL, WEB_UPLOADER_EMAIL)
    
    return {
        "name":name,
        "email":email
    }    

STAGING_DATABASE = "staging"
HOST_PATH = "mechanochemistry.chem.tamu.edu"
@bp.route("/api/upload", methods=["POST"])
def upload_dataset():
    """Parses and validates an authenticated contribution before storing it."""

    database_name = flask.request.args.get("database")
    try:
        auth_info = authentication.gh_get_cache_user_info()
        if auth_info is None:
            raise ValueError("unauthenticated users can't upload data")
        if (database_name is None or database_name != STAGING_DATABASE) and not auth_info["member"]:
            raise ValueError("only CMCC members can upload to primary, contribute to `staging` instead")

        uploader_info = get_uploader_info()
        file_name = flask.request.files['uploadFile'].filename
        from ..database import auxiliary
        body = auxiliary.read_upload(flask.request.files['uploadFile'])
        auxiliary_files = auxiliary.collect_uploads([
            attachment for key, attachment in flask.request.files.items(multi=True) if key != 'uploadFile'])

        perform_backup = flask.request.args.get("perform_backup")
        if (
            (perform_backup is None or len(perform_backup.strip()) == 0)
            and (database_name is None or database_name == "cmcc")
        ):
            origin_url = flask.request.args.get("origin_url")
            if origin_url is not None:
                origin_parse = urllib.parse.urlsplit(origin_url)
                perform_backup = origin_parse.hostname == HOST_PATH
            else:
                perform_backup = False
        if isinstance(perform_backup, str):
            value = perform_backup.strip().lower()
            if value not in {'0', '1', 'true', 'false', 'yes', 'no'}:
                raise ValueError('perform_backup must be true or false')
            perform_backup = value in {'1', 'true', 'yes'}
        
        # Enforce the development policy even if a request explicitly asks for a backup.
        perform_backup = bool(perform_backup) and backups.github_backups_enabled()

        dataset = datasets.prep_and_create_pb_dataset(
            file_name,
            body,
            perform_backup=perform_backup,
            uploader_username=auth_info["username"],
            uploader_name=uploader_info["name"],
            uploader_email=uploader_info["email"],
            auxiliary_files=auxiliary_files
            )
        external = auxiliary.external_log_uploads(dataset, auxiliary_files)
        with auxiliary.saved_uploads(dataset, external, perform_backup):
            manage.add_dataset(dataset, database_name=database_name)

        backup_status = {"attempted": bool(perform_backup), "succeeded": False}
        if perform_backup:
            try:
                result = backups.git_backup()
                backup_status["succeeded"] = not (isinstance(result, dict) and result.get("skipped"))
            except OSError as e:
                from cmccdb_schema.logging_helpers import get_logger
                logger = get_logger('uploads')
                logger.exception("GitHub backup failed after database upload")
                backup_status["error"] = "Database upload succeeded, but GitHub backup failed; retry the normal backup process."
        return {'dataset_id':dataset.dataset_id, 'auxiliary_files':sorted(external),
                'github_backup':backup_status}
    except Exception as error:  # pylint: disable=broad-except
        return flask.abort(handlers.make_error_response(error, 406))

@bp.route('/api/auxiliary/<dataset_id>/<filename>', methods=['GET'])
def download_auxiliary(dataset_id, filename):
    from io import BytesIO
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from cmccdb_schema.orm.mappers import Mappers
    from cmccdb_schema.proto import reaction_pb2
    engine = manage.get_engine(database_name=flask.request.args.get('database'))
    try:
        with Session(engine) as session:
            rows = session.execute(select(Mappers.Reaction.proto).join(Mappers.Dataset)
                .where(Mappers.Dataset.dataset_id == dataset_id))
            for (proto,) in rows:
                reaction = reaction_pb2.Reaction.FromString(bytes(proto))
                data = reaction.provenance.reaction_metadata.get('attachment:' + filename)
                if data is not None and data.WhichOneof('kind') == 'bytes_value':
                    return flask.send_file(BytesIO(data.bytes_value), as_attachment=True, download_name=filename)
        flask.abort(404)
    finally:
        engine.dispose()

@bp.route("/api/reconfigure", methods=["POST"])
def reconfigure_database():
    """Writes the request body to the datasets table without validation."""

    database_name = flask.request.args.get("database")
    try:
        auth_info = authentication.gh_get_cache_user_info()
        if auth_info is None:
            raise ValueError("unauthenticated users can't reconfigure databases")
        if not auth_info["owner"]:
            raise ValueError("only CMCC admins can reconfigure databases")

        manage.reset_database(database_name, force_quit=True)
        manage.configure_database(database_name)
        return handlers.make_string_response("ok")
    except Exception as error:  # pylint: disable=broad-except
        return flask.abort(handlers.make_error_response(error, 406))

@bp.route("/api/delete/<dataset_id>", methods=["POST"])
def delete_dataset(dataset_id):
    """Writes the request body to the datasets table without validation."""
    try:
        auth_info = authentication.gh_get_cache_user_info()
        if auth_info is None:
            raise ValueError("unauthenticated users can't delete datasets")
        if not auth_info["owner"]:
            raise ValueError("only CMCC admins can delete datasets")

        database_name = flask.request.args.get("database")
        manage.delete_dataset(dataset_id, database_name=database_name)
        return handlers.make_string_response("ok")
    except Exception as error:  # pylint: disable=broad-except
        return flask.abort(handlers.make_error_response(error, 406))

@bp.route("/api/rebuild-proto", methods=["POST"])
def rebuild_proto(dataset_id):
    try:
        auth_info = authentication.gh_get_cache_user_info()
        if auth_info is None:
            raise ValueError("unauthenticated users can't rebuild the proto")
        if not auth_info["owner"]:
            raise ValueError("only CMCC admins can rebuild the proto")

        datasets.rebuild_proto()
        return handlers.make_string_response("ok")
    except Exception as error:  # pylint: disable=broad-except
        return flask.abort(handlers.make_error_response(error, 406))

ENDPOINT_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "endpoints")


def dev_endpoints_enabled():
    """The /api/dev endpoints (client/endpoints/*.py, reloaded at each call) run only where
    CMCCDB_DEV_ENDPOINTS=true: a development instance (start_app.sh turns them on with CMCCDB_DEV_BACKEND)."""
    return os.environ.get("CMCCDB_DEV_ENDPOINTS", "false").strip().lower() in ("true", "1", "yes", "on")


@bp.route("/api/dev/<endpoint>/<name>", methods=["GET", "POST"])
def test_endpoint(endpoint, name):
    import importlib, os, sys

    if not dev_endpoints_enabled():
        return flask.abort(404)

    if ENDPOINT_FOLDER not in sys.path:
        sys.path.insert(0, ENDPOINT_FOLDER)
    
    try:
        # auth_info = authentication.gh_get_cache_user_info()
        # if auth_info is None:
        #     raise ValueError("unauthenticated users can't use the dev endpoints")
        # if not auth_info["owner"]:
        #     raise ValueError("only CMCC admins can use the dev endpoints databases")

        caller = None
        if endpoint+".py" in os.listdir(ENDPOINT_FOLDER):
            if endpoint in sys.modules:
                mod = importlib.reload(sys.modules[endpoint])
            else:
                mod = importlib.import_module(endpoint)
            caller = getattr(mod, name, None)
        if caller is None:
            raise ImportError(f"No endpoint {endpoint}.{name}")
        return caller()

    except Exception as error:  # pylint: disable=broad-except
        return flask.abort(handlers.make_error_response(error, 406))
