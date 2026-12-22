import magic

CONTENT_TYPE_ICO = "image/x-icon"
CONTENT_TYPE_JPG = "image/jpeg"
CONTENT_TYPE_PNG = "image/png"

CONTENT_TYPE_PDF = "application/pdf"


def get_content_type(file):
    position = file.tell()
    try:
        file.seek(0)
        return magic.from_buffer(file.read(2048), mime=True)
    finally:
        file.seek(position)
