"""MotionFrame: a dependency-free Python web UI for dynamic photo conversion.

The conversion itself uses command-line FFmpeg. Apple and Google metadata is
written directly by Python and FFmpeg.
"""

from __future__ import annotations

import cgi
import json
import os
import mimetypes
import shutil
import struct
import subprocess
import tempfile
import uuid
import zipfile
from http import HTTPStatus
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
TEMPLATE = ROOT / "templates" / "index.html"
MAX_UPLOAD_BYTES = 1024 * 1024 * 1024


class ConversionError(RuntimeError):
    """An error that can be presented safely in the user interface."""


def tool(name: str) -> str:
    """Find a required tool from PATH or an explicit environment override."""
    executable = shutil.which(name)
    if not executable:
        explicit = os.environ.get(f"MOTIONFRAME_{name.upper()}")
        if explicit and Path(explicit).is_file():
            executable = explicit
    if not executable:
        raise ConversionError(f"未找到 {name}。请安装后重新启动服务，并确认它已加入 PATH。")
    return executable


def run(*args: str) -> None:
    try:
        subprocess.run(args, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except subprocess.CalledProcessError as error:
        details = error.stderr.strip().splitlines()
        raise ConversionError(details[-1] if details else "视频转码失败，请尝试其他视频文件。") from error


def probe_duration(source: Path) -> float:
    try:
        output = subprocess.run(
            [tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(source)],
            check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
        ).stdout.strip()
        return float(output)
    except (ValueError, subprocess.CalledProcessError) as error:
        raise ConversionError("无法读取该视频的时长。") from error


def extract_still(source: Path, at: float, output: Path) -> None:
    run(tool("ffmpeg"), "-y", "-ss", f"{at:.3f}", "-i", str(source), "-frames:v", "1", "-q:v", "2", str(output))


def transcode_video(source: Path, start: float, duration: float, output: Path, *, apple: bool, identifier: str = "") -> None:
    command = [
        tool("ffmpeg"), "-y", "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{duration:.3f}",
        "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart+use_metadata_tags" if apple else "+faststart",
    ]
    if apple:
        command.extend([
            "-metadata", f"com.apple.quicktime.content.identifier={identifier}",
            "-metadata", "com.apple.quicktime.still-image-time=0",
        ])
    run(*command, str(output))


def write_apple_pair_metadata(photo: Path, movie: Path, identifier: str) -> None:
    """Write the identifiers Apple Photos uses to join a JPG and MOV."""
    inject_apple_makernote(photo, identifier)


def inject_apple_makernote(photo: Path, identifier: str) -> None:
    """Add Apple MakerNote tag 0x0011 (ContentIdentifier) to a JPEG.

    FFmpeg-generated covers don't contain a MakerNote IFD, and a MakerNote
    cannot be created through ordinary metadata assignment. Apple MakerNotes
    are a small TIFF IFD prefixed by ``Apple iOS\\0``. This creates a minimal
    Exif APP1 block containing only the pairing identifier Apple Photos needs.
    """
    image = photo.read_bytes()
    if image[:2] != b"\xff\xd8":
        raise ConversionError("无法生成 JPEG 封面。")
    value = identifier.encode("ascii") + b"\0"
    maker_header = b"Apple iOS\0" + b"\0" * 4
    maker_value_offset = len(maker_header) + 2 + 12 + 4
    maker_note = maker_header + struct.pack("<H", 1)
    maker_note += struct.pack("<HHII", 0x0011, 2, len(value), maker_value_offset)
    maker_note += struct.pack("<I", 0) + value

    ifd0_offset, exif_ifd_offset = 8, 26
    maker_offset = exif_ifd_offset + 2 + 12 + 4
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", ifd0_offset)
    tiff += struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, exif_ifd_offset) + struct.pack("<I", 0)
    tiff += struct.pack("<H", 1) + struct.pack("<HHII", 0x927C, 7, len(maker_note), maker_offset) + struct.pack("<I", 0)
    tiff += maker_note
    payload = b"Exif\0\0" + tiff
    if len(payload) + 2 > 65535:
        raise ConversionError("Apple 封面元数据过长。")
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    photo.write_bytes(image[:2] + app1 + image[2:])


def build_google_motion_photo(photo: Path, movie: Path, output: Path) -> None:
    """Create Google's JPEG + XMP + appended MP4 Motion Photo format."""
    image, video = photo.read_bytes(), movie.read_bytes()
    if image[:2] != b"\xff\xd8":
        raise ConversionError("无法生成 JPEG 封面。")
    xmp = f'''<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" GCamera:MicroVideo="1" GCamera:MicroVideoVersion="1" GCamera:MicroVideoOffset="{len(video)}" GCamera:MicroVideoPresentationTimestampUs="0" />
</rdf:RDF></x:xmpmeta><?xpacket end="w"?>'''.encode("utf-8")
    payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp
    if len(payload) + 2 > 65535:
        raise ConversionError("封面元数据过长。")
    app1 = b"\xff\xe1" + (len(payload) + 2).to_bytes(2, "big") + payload
    output.write_bytes(image[:2] + app1 + image[2:] + video)


def conversion(form: cgi.FieldStorage) -> tuple[Path, str, str, Path]:
    mode = form.getfirst("mode")
    video = form["video"] if "video" in form else None
    if mode not in {"apple", "google"}:
        raise ConversionError("请选择输出格式。")
    if video is None or not getattr(video, "filename", ""):
        raise ConversionError("请先选择视频文件。")
    try:
        duration = float(form.getfirst("duration", ""))
        cover = float(form.getfirst("cover_time", ""))
    except ValueError as error:
        raise ConversionError("转换参数无效。") from error
    if not 1 <= duration <= 5 or not 0 <= cover <= 36000:
        raise ConversionError("转换参数超出允许范围。")

    temp_dir = Path(tempfile.mkdtemp(prefix="motionframe-"))
    try:
        suffix = Path(video.filename).suffix.lower() or ".mp4"
        source = temp_dir / f"source{suffix}"
        with source.open("wb") as target:
            shutil.copyfileobj(video.file, target)
        original_duration = probe_duration(source)
        clip_duration = min(duration, original_duration)
        if clip_duration < 0.2:
            raise ConversionError("视频太短，无法转换。")
        cover = min(max(0, cover), original_duration)
        start = max(0, min(cover - clip_duration / 2, original_duration - clip_duration))
        still = temp_dir / "cover.jpg"
        extract_still(source, cover, still)
        if mode == "apple":
            identifier = str(uuid.uuid4()).upper()
            movie = temp_dir / "live-photo.mov"
            transcode_video(source, start, clip_duration, movie, apple=True, identifier=identifier)
            write_apple_pair_metadata(still, movie, identifier)
            bundle = temp_dir / "live-photo-apple.zip"
            with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(still, "live-photo.jpg")
                archive.write(movie, "live-photo.mov")
                archive.writestr("README.txt", f"Apple Live Photo pairing ID: {identifier}\n请将 JPG 和 MOV 一起导入 Apple Photos。\n")
            return bundle, "live-photo-apple.zip", "application/zip", temp_dir
        movie = temp_dir / "motion-video.mp4"
        transcode_video(source, start, clip_duration, movie, apple=False)
        motion_photo = temp_dir / "motion-photo-google.jpg"
        build_google_motion_photo(still, movie, motion_photo)
        return motion_photo, "motion-photo-google.jpg", "image/jpeg", temp_dir
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


class MotionFrameHandler(BaseHTTPRequestHandler):
    server_version = "MotionFrame/1.0"

    def send_json(self, code: int, payload: dict[str, str]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def serve_file(self, file: Path) -> None:
        if not file.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        data = file.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(str(file))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = unquote(urlparse(self.path).path)
        if path == "/":
            self.serve_file(TEMPLATE)
            return
        if path.startswith("/static/"):
            candidate = (STATIC / path.removeprefix("/static/")).resolve()
            if candidate.is_relative_to(STATIC.resolve()):
                self.serve_file(candidate)
                return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/convert":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if int(self.headers.get("Content-Length", "0")) > MAX_UPLOAD_BYTES:
            self.send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "视频超过 1 GB 限制。"})
            return
        if "multipart/form-data" not in self.headers.get_content_type():
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "请使用表单上传视频。"})
            return
        try:
            form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": self.headers["Content-Type"]})
            output, filename, content_type, temp_dir = conversion(form)
            try:
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(output.stat().st_size))
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.end_headers()
                with output.open("rb") as file:
                    shutil.copyfileobj(file, self.wfile)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)
        except ConversionError as error:
            self.send_json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(error)})
        except Exception as error:
            self.log_error("Conversion error: %s", error)
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "转换失败，请确认视频格式和依赖工具。"})


if __name__ == "__main__":
    print("MotionFrame is running at http://127.0.0.1:4173")
    ThreadingHTTPServer(("127.0.0.1", 4173), MotionFrameHandler).serve_forever()
