import hashlib
import os
import secrets
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "pdf", "txt", "doc", "docx"}
ALLOWED_MIME_TYPES = {
    "image/png", "image/jpeg", "application/pdf", "text/plain",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def allowed_file(filename, mimetype):
    extension = filename.rsplit(".", 1)[1].lower() if "." in filename else ""
    return extension in ALLOWED_EXTENSIONS and mimetype in ALLOWED_MIME_TYPES


def save_evidence(file, upload_folder):
    original_name = secure_filename(file.filename)
    extension = original_name.rsplit(".", 1)[1].lower() if "." in original_name else "bin"
    stored_name = f"{secrets.token_hex(16)}.{extension}"
    os.makedirs(upload_folder, exist_ok=True)
    path = os.path.join(upload_folder, stored_name)
    file.save(path)
    digest = sha256_file(path)
    return original_name, stored_name, digest, os.path.getsize(path)


def sha256_file(path):
    sha = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()
