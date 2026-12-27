from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    session,
    send_file,
    flash
)

import io
import json
import os
import traceback

from .tdw_filehandler_secure import FileHandlerTDWSecure, load_names_map
from .tdw_logincode_export_secure import LogincodeExporterSecureRAM
from .tdw_selection_export_secure import SelectionExporterSecureRAM

from .sms_filehandler import FileHandler as FileHandlerSMS
from .sms_logincode_export import LogincodeExporter as LogincodeExporterSMS
from .sms_selection_export import SelectionExporter as SelectionExporterSMS
from .sms_selection_engine import run_engine as run_sms_engine
from .sms_assignment_export import AssignmentExporter as AssignmentExporterSMS
from .backup import BackupError
from .backup_views import backup_before_change, backup_after_change, show_backup_message
from . import db

admin_views = Blueprint("admin_views", __name__, static_folder="static")

_current_dir = os.path.dirname(os.path.abspath(__file__))
_module_status_path = os.path.join(_current_dir, "data", "module_status.json")


# ------------------------------------------------------------------
# Decorator


from functools import wraps


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("admin_logged_in"):
            # A form can't be sent again after the login, so only pages are remembered
            if request.method != "GET":
                return redirect("/admin_login")
            # Preserve the original URL for redirect after login
            return redirect(f"/admin_login?next={request.url}")
        return f(*args, **kwargs)

    return decorated_function


# ------------------------------------------------------------------
# Routing for TDW admin views

# Dashboard functionality removed - using panel structure instead

@admin_views.route("/admin/tdw/panel", methods=["GET", "POST"])  # Added /admin prefix
@admin_required
def tdw_Panel():
    with open(_module_status_path, "r") as f:
        module_status = json.load(f)
        ms = module_status["modules"]["TdW"]
    return render_template("admin/tdw_panel.html", status=ms)


@admin_views.route("/admin/tdw/upload_file", methods=["POST"])
@admin_required
def tdw_upload_file():
    if "file" not in request.files:
        return redirect("/admin/tdw/panel")  # Use absolute path
    file = request.files["file"]
    if file.filename == "":
        return redirect("/admin/tdw/panel")  # Use absolute path

    # The import wipes all TdW data, so back it up first
    try:
        backup_before_change()
    except BackupError as e:
        show_backup_message(f"Nothing was imported. {e}", ok=False)
        return redirect("/admin/tdw/panel")

    # The folder is not in the repository, so it is missing on a new install
    os.makedirs("app/data/tdw/uploads", exist_ok=True)
    file.save("app/data/tdw/uploads/workbook.xlsx")

    FileHandlerTDWSecure()
    backup_after_change()
    return redirect("/admin/tdw/panel")  # Use absolute path


@admin_views.route("/admin/tdw/module_status", methods=["POST"])
@admin_required
def tdw_module_status():
    with open(_module_status_path, "r") as f:
        data = json.load(f)

    current_status = data["modules"]["TdW"]

    if current_status == "active":
        data["modules"]["TdW"] = "inactive"
    else:
        data["modules"]["TdW"] = "active"

    with open(_module_status_path, "w") as f:
        json.dump(data, f, indent=4)

    backup_after_change()
    return redirect("/admin/tdw/panel")  # Use absolute path


@admin_views.route("/admin/tdw/export_logincodes", methods=["POST"])
@admin_required
def tdw_export_logincodes_route():
    if request.method == "POST":
        # Require file upload to get names
        if "file" not in request.files:
            return redirect("/admin/tdw/panel")
        file = request.files["file"]
        if file.filename == "":
            return redirect("/admin/tdw/panel")

        try:
            # Load names into RAM only
            names_map = load_names_map(file)

            # Export using names from RAM (returns BytesIO buffer)
            zip_buffer = LogincodeExporterSecureRAM(names_map)

            # Send file directly to user without saving to disk
            return send_file(
                zip_buffer,
                as_attachment=True,
                download_name="TdW_Logincodes_Secure.zip",
                mimetype="application/zip"
            )
        except Exception as e:
            print(f"Error exporting login codes: {e}")
            traceback.print_exc()
            return redirect("/admin/tdw/panel")


@admin_views.route("/admin/tdw/export_selections", methods=["POST"])
@admin_required
def tdw_export_selections():
    if request.method == "POST":
        # Require file upload to get names
        if "file" not in request.files:
            return redirect("/admin/tdw/panel")
        file = request.files["file"]
        if file.filename == "":
            return redirect("/admin/tdw/panel")

        try:
            # Load names into RAM only
            names_map = load_names_map(file)

            # Export using names from RAM (returns BytesIO buffer)
            excel_buffer = SelectionExporterSecureRAM(db, names_map)

            if excel_buffer is None:
                return redirect("/admin/tdw/panel")

            # Send file directly to user without saving to disk
            return send_file(
                excel_buffer,
                as_attachment=True,
                download_name="TdW_Selections_Secure.xlsx",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        except Exception as e:
            print(f"Error exporting selections: {e}")
            traceback.print_exc()
            return redirect("/admin/tdw/panel")
    else:
        return redirect("/admin/tdw/panel")


@admin_views.route("/admin/admin_logout")  # Added /admin prefix
@admin_required
def admin_logout():
    session["admin_logged_in"] = False
    return redirect("/admin_login")  # Use absolute path




# ------------------------------------------------------------------
# Routing for SMS admin views

@admin_views.route("/admin/sms/panel", methods=["GET", "POST"])  # Added /admin prefix
@admin_required
def sms_Panel():
    with open(_module_status_path, "r") as f:
        module_status = json.load(f)
        ms = module_status["modules"]["SmS"]
    return render_template("admin/sms_panel.html", status=ms)


@admin_views.route("/admin/sms/upload_file", methods=["POST"])
@admin_required
def sms_upload_file():
    if "file" not in request.files:
        return redirect("/admin/sms/panel")
    file = request.files["file"]
    if file.filename == "":
        return redirect("/admin/sms/panel")

    # Privacy: never persist student data to disk. Read the upload into a
    # BytesIO and process it entirely in RAM. The buffer is dropped when this
    # function returns.
    buffer = io.BytesIO(file.read())
    print(f"Received SMS upload in memory: {buffer.getbuffer().nbytes} bytes")

    try:
        # The import wipes all SmS data, so back it up first
        backup_before_change()
        skipped = FileHandlerSMS(buffer)
        backup_after_change()
        flash("Daten erfolgreich hochgeladen und verarbeitet.", "success")
        if skipped:
            # Shortened, because the message has to fit into the session cookie
            more = f" und {len(skipped) - 10} weitere" if len(skipped) > 10 else ""
            flash(f"Nicht importiert: {', '.join(skipped[:10])}{more}. Dort fehlt ein Wert, "
                  "eine Zahl ist ungültig oder die ID gibt es schon.", "error")
    except Exception as e:
        print(f"FileHandlerSMS failed: {e}")
        flash(f"Upload fehlgeschlagen, es wurde nichts geändert: {e}", "error")
    finally:
        buffer.close()

    return redirect("/admin/sms/panel")


@admin_views.route("/admin/sms/module_status", methods=["POST"])
@admin_required
def sms_module_status():
    with open(_module_status_path, "r") as f:
        data = json.load(f)

    current_status = data["modules"]["SmS"]

    if current_status == "active":
        data["modules"]["SmS"] = "inactive"
    else:
        data["modules"]["SmS"] = "active"

    with open(_module_status_path, "w") as f:
        json.dump(data, f, indent=4)

    backup_after_change()
    return redirect("/admin/sms/panel")  # Use absolute path


@admin_views.route("/admin/sms/export_logincodes", methods=["POST"])
@admin_required
def sms_export_logincodes_route():
    if "names_file" not in request.files or request.files["names_file"].filename == "":
        return redirect("/admin/sms/panel")
    names_file = request.files["names_file"]
    zip_buffer = LogincodeExporterSMS(names_file)
    return send_file(
        zip_buffer,
        as_attachment=True,
        download_name="SmS_Logincodes.zip",
        mimetype="application/zip"
    )

    
        


@admin_views.route("/admin/sms/export_selections", methods=["POST"])
@admin_required
def sms_export_selections():
    if "names_file" not in request.files or request.files["names_file"].filename == "":
        return redirect("/admin/sms/panel")
    names_file = request.files["names_file"]
    buffer = SelectionExporterSMS(db, names_file)
    return send_file(
        buffer,
        as_attachment=True,
        download_name="Kurs_Wuensche.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


@admin_views.route("/admin/sms/run_engine", methods=["POST"])
@admin_required
def sms_run_engine():
    try:
        stats = run_sms_engine(db)
        backup_after_change()
        total = stats["total_students"]
        parts = [f"Total Students: {total}"]
        if stats.get("happiness_score") is not None:
            parts.append(f"Happiness Score: {stats['happiness_score']} (best of {stats.get('restarts', 1)} attempts)")
        for key, count in stats["satisfaction"].items():
            percent = (count / total * 100) if total > 0 else 0
            parts.append(f"{key}: {count} ({percent:.1f}%)")
        flash("Engine completed. " + " | ".join(parts), "success")
    except Exception as e:
        flash(f"Engine error: {e}", "error")
    return redirect("/admin/sms/panel")


@admin_views.route("/admin/sms/export_assignments", methods=["POST"])
@admin_required
def sms_export_assignments():
    if "names_file" not in request.files or request.files["names_file"].filename == "":
        return redirect("/admin/sms/panel")
    names_file = request.files["names_file"]
    buffer = AssignmentExporterSMS(db, names_file)
    return send_file(
        buffer,
        as_attachment=True,
        download_name="Kurs_Zuteilungen.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )