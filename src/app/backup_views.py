# subdomain\src\app\backup_views.py
# Routes and timer command for the backups, plus the helpers the other views use
# to back up around imports, engine runs and module switches.
# The section in the admin panels is templates/admin/_backups.html.

import os

import click
from flask import (
    Blueprint,
    abort,
    current_app,
    has_request_context,
    jsonify,
    redirect,
    request,
    send_from_directory,
    session,
)

from . import db
from .backup import (
    MODULES,
    BackupError,
    any_module_active,
    backup_path,
    compare_counts,
    compare_rows,
    create_backup,
    list_backups,
    prune_backups,
    restore_module,
)

backups = Blueprint("backups", __name__, url_prefix="/admin/backups", cli_group=None)


def _live():
    return db.engine.url.database


def _folder():
    return os.path.join(current_app.instance_path, "backup")


def _status_path():
    return os.path.join(current_app.root_path, "data", "module_status.json")


# ------------------------------------------------------------------
# Helpers for the other views


def backup_before_change():
    """Call before data is overwritten. Raises BackupError, so the change must not happen then."""
    create_backup(_live(), _folder())


def backup_after_change():
    """Call after data was changed. A failure is reported, but does not stop anything."""
    try:
        create_backup(_live(), _folder())
    except BackupError as e:
        warning = f"Warning: {e}"
        print(warning)
        show_backup_message(warning, ok=False)
        return warning


def show_backup_message(text, ok=True):
    """Show a message in the backup section the next time a panel is opened."""
    if has_request_context():
        session["backup_message"] = {"text": text, "ok": ok}


@backups.app_context_processor
def _panel_data():
    # Functions, so that other pages don't read the backup folder for nothing
    return {
        "list_backups": lambda: list_backups(_folder()),
        "any_module_active": lambda: any_module_active(_status_path()),
        "pop_backup_message": lambda: session.pop("backup_message", None),
    }


# ------------------------------------------------------------------
# Timer command: flask --app main backup


@backups.cli.command("backup")
def backup_command():
    """Back up the database if a module is active (run by the server's timer)."""
    if not any_module_active(_status_path()):
        click.echo("No module is active, no backup needed.")
        return
    try:
        click.echo(f"Created {create_backup(_live(), _folder())}")
    except BackupError as e:
        raise click.ClickException(str(e))


# ------------------------------------------------------------------
# Routes


@backups.before_request
def _require_admin():
    if not session.get("admin_logged_in"):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(error="Your session has expired. Please log in again."), 401
        return redirect("/admin_login")


def _to_panel(module):
    if module not in MODULES:
        abort(404)
    return redirect(f"/admin/{module}/panel#backups")


@backups.route("/<module>/create", methods=["POST"])
def create(module):
    response = _to_panel(module)
    try:
        show_backup_message(f"Backup created: {create_backup(_live(), _folder())}")
    except BackupError as e:
        show_backup_message(str(e), ok=False)
    return response


@backups.route("/<module>/restore", methods=["POST"])
def restore(module):
    response = _to_panel(module)
    name = request.form.get("file")
    try:
        path = backup_path(_folder(), name)
        # Clean up only afterwards, it could delete the very backup being restored
        safety = create_backup(_live(), _folder(), prune=False)
        restore_module(_live(), path, module)
        prune_backups(_folder())
        show_backup_message(f"{MODULES[module].label} was restored from {name}. The state before that is saved as {safety}.")
    except BackupError as e:
        show_backup_message(f"Nothing was restored. {e}", ok=False)
    return response


@backups.route("/<module>/compare")
def compare(module):
    path = backup_path(_folder(), request.args.get("file"))
    return jsonify(tables=compare_counts(_live(), path, module))


@backups.route("/<module>/compare/<table>")
def compare_table(module, table):
    path = backup_path(_folder(), request.args.get("file"))
    offset = request.args.get("offset", 0, type=int)
    return jsonify(compare_rows(_live(), path, module, table, offset))


@backups.errorhandler(BackupError)
def _compare_failed(error):
    return jsonify(error=str(error)), 409


@backups.route("/download/<name>")
def download(name):
    try:
        backup_path(_folder(), name)
    except BackupError:
        abort(404)
    return send_from_directory(_folder(), name, as_attachment=True)
