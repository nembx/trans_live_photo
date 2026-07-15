import tempfile
import unittest
from pathlib import Path

from app import build_google_motion_photo, inject_apple_makernote


class GoogleMotionPhotoTests(unittest.TestCase):
    def test_embeds_xmp_and_appends_the_entire_mp4(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # Minimal marker-based fixtures are enough: the function only wraps bytes.
            jpeg = b"\xff\xd8JPEG-DATA\xff\xd9"
            mp4 = b"MP4-DATA-123"
            photo, movie, output = root / "cover.jpg", root / "movie.mp4", root / "motion.jpg"
            photo.write_bytes(jpeg)
            movie.write_bytes(mp4)

            build_google_motion_photo(photo, movie, output)
            result = output.read_bytes()

            self.assertTrue(result.startswith(b"\xff\xd8\xff\xe1"))
            self.assertIn(b'GCamera:MicroVideo="1"', result)
            self.assertIn(b'GCamera:MicroVideoOffset="12"', result)
            self.assertTrue(result.endswith(mp4))


class AppleLivePhotoTests(unittest.TestCase):
    def test_injects_the_apple_content_identifier_tag(self):
        with tempfile.TemporaryDirectory() as directory:
            photo = Path(directory) / "cover.jpg"
            photo.write_bytes(b"\xff\xd8JPEG-DATA\xff\xd9")
            inject_apple_makernote(photo, "PAIR-ID")
            result = photo.read_bytes()

            self.assertIn(b"Exif\0\0II", result)
            self.assertIn(b"Apple iOS\0", result)
            self.assertIn(b"PAIR-ID\0", result)


if __name__ == "__main__":
    unittest.main()
