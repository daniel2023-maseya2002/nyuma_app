"""
Reusable validators for property-related uploads.

Enforced at the model layer (via upload_to callables + validators) so that
invalid images are rejected even if uploaded through the Django admin
or shell, not only through the API (which will land in Step 4).
"""

from django.core.exceptions import ValidationError
from PIL import Image

# Allowed image formats (Pillow format strings)
ALLOWED_IMAGE_FORMATS = {'JPEG', 'PNG', 'WEBP'}

# Max upload size in bytes (5 MB)
MAX_IMAGE_SIZE = 5 * 1024 * 1024

# Minimum dimensions (width, height)
MIN_IMAGE_DIMENSIONS = (400, 400)


def validate_image_file(file_obj):
    """
    Validate an uploaded image:
      - Format is JPEG / PNG / WEBP
      - File size <= MAX_IMAGE_SIZE
      - Width and height >= MIN_IMAGE_DIMENSIONS

    Raises ValidationError with a user-facing message on failure.
    """
    if file_obj.size > MAX_IMAGE_SIZE:
        raise ValidationError(
            f'Image is too large ({file_obj.size} bytes). '
            f'Maximum size is {MAX_IMAGE_SIZE // (1024 * 1024)} MB.'
        )

    # Pillow's `verify()` consumes the stream — we must reopen afterwards
    try:
        img = Image.open(file_obj)
        img.verify()
        fmt = img.format
    except Exception:
        raise ValidationError('File is not a valid image.')

    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError(
            f'Unsupported image format "{fmt}". '
            f'Allowed formats: JPEG, PNG, WEBP.'
        )

    # Reopen for dimension check (verify() may have consumed stream state)
    file_obj.seek(0)
    img = Image.open(file_obj)
    width, height = img.size
    min_w, min_h = MIN_IMAGE_DIMENSIONS
    if width < min_w or height < min_h:
        raise ValidationError(
            f'Image is too small ({width}×{height} px). '
            f'Minimum dimensions are {min_w}×{min_h} px.'
        )

    # Leave file pointer at start for Django's storage layer
    file_obj.seek(0)
    return file_obj