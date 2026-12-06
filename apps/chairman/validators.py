from pathlib import Path
import uuid
import warnings

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.utils.deconstruct import deconstructible


MAX_EVENT_IMAGE_SIZE = 8 * 1024 * 1024
EVENT_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
IMAGE_FORMATS = {
    ".jpg": ("JPEG", b"\xff\xd8\xff"),
    ".jpeg": ("JPEG", b"\xff\xd8\xff"),
    ".png": ("PNG", b"\x89PNG\r\n\x1a\n"),
    ".webp": ("WEBP", b"RIFF"),
}


def _event_image_upload_path(directory, filename):
    extension = Path(filename).suffix.lower()
    return f"diocesan-events/{directory}/{uuid.uuid4().hex}{extension}"


def event_poster_upload_path(instance, filename):
    return _event_image_upload_path("posters", filename)


def event_image_upload_path(instance, filename):
    return _event_image_upload_path("photos", filename)


@deconstructible
class EventImageValidator:
    def __call__(self, uploaded_file):
        if not isinstance(uploaded_file, UploadedFile):
            return

        from PIL import Image, UnidentifiedImageError

        if uploaded_file.size > MAX_EVENT_IMAGE_SIZE:
            raise ValidationError("Event images must not exceed 8 MB.")

        extension = Path(uploaded_file.name).suffix.lower()
        if extension not in EVENT_IMAGE_EXTENSIONS:
            raise ValidationError(
                "Upload a JPEG, PNG, or WebP event image."
            )

        image_format, signature = IMAGE_FORMATS[extension]
        uploaded_file.seek(0)
        header = uploaded_file.read(16)
        uploaded_file.seek(0)
        signature_matches = (
            header.startswith(signature)
            and (
                extension != ".webp"
                or header[8:12] == b"WEBP"
            )
        )
        if not signature_matches:
            raise ValidationError(
                "The image contents do not match the file extension."
            )

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(uploaded_file) as image:
                    if image.format != image_format:
                        raise ValidationError(
                            "Upload a valid JPEG, PNG, or WebP image."
                        )
                    width, height = image.size
                    if (
                        width < 100
                        or height < 100
                        or width > 8000
                        or height > 8000
                    ):
                        raise ValidationError(
                            "Event images must be between 100 and 8,000 "
                            "pixels in each dimension."
                        )
                    image.verify()
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ):
            raise ValidationError(
                "The uploaded file is not a valid, readable image."
            ) from None
        finally:
            uploaded_file.seek(0)


validate_event_image = EventImageValidator()



def news_cover_upload_path(instance, filename):
    return _event_image_upload_path("news/covers", filename)


def news_image_upload_path(instance, filename):
    return _event_image_upload_path("news/photos", filename)
