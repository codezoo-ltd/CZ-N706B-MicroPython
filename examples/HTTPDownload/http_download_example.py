"""Download a 10 KiB range to the Pico filesystem, without speed tests."""
import os
import errno
import hashlib
import binascii
from cz_net import run_with_ppp
from cz_http import request

SERVER_HOST = "dl.testfile.cc"
SERVER_PORT = 80
DOWNLOAD_PATH = "/10kb.dat"
TARGET_FILE = "/http_10k.bin"
TEMP_FILE = "/http_10k.bin.part"
EXPECTED_BYTES = 10240
READ_BYTES = 512
SOCKET_TIMEOUT_S = 20


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def prepare_download_files():
    # Delete only the two configured download paths, before enabling PPP.
    for path in (TARGET_FILE, TEMP_FILE):
        try:
            os.remove(path)
        except OSError as error:
            if not error.args or error.args[0] != errno.ENOENT:
                print("[FILE ERROR] Cannot remove:", path)
                raise
            print("[FILE] Absent; deletion skipped:", path)
        else:
            print("[FILE] Deleted existing file:", path)


def application():
    response = None
    created = False
    sha = hashlib.sha256()
    count = 0
    try:
        response = request(SERVER_HOST, SERVER_PORT, DOWNLOAD_PATH,
                           headers={"Range": "bytes=0-{}".format(EXPECTED_BYTES - 1)},
                           timeout=SOCKET_TIMEOUT_S)
        if response.status not in (200, 206):
            raise OSError("Download HTTP status not 200/206", response.status)
        if response.status == 206:
            content_range = response.headers.get("content-range", "")
            expected = "bytes 0-{}/".format(EXPECTED_BYTES - 1)
            if not content_range.startswith(expected):
                raise ValueError("Unexpected HTTP range response")
        length = response.headers.get("content-length")
        if length is not None and int(length) != EXPECTED_BYTES:
            raise ValueError("Download content length differs from expected size")
        with open(TEMP_FILE, "wb") as file:
            created = True
            while True:
                block = response.read(READ_BYTES)
                if not block:
                    break
                count += len(block)
                if count > EXPECTED_BYTES:
                    raise ValueError("Download exceeds requested size")
                if file.write(block) != len(block):
                    raise OSError("Download file write incomplete")
                sha.update(block)
        if count != EXPECTED_BYTES or os.stat(TEMP_FILE)[6] != EXPECTED_BYTES:
            raise ValueError("Downloaded file size mismatch")
        os.rename(TEMP_FILE, TARGET_FILE)
        print("[FILE]", TARGET_FILE, "bytes:", count)
        print("[SHA256]", binascii.hexlify(sha.digest()).decode())
        return True
    finally:
        if response is not None:
            response.close()
        if created and exists(TEMP_FILE):
            os.remove(TEMP_FILE)


def main():
    prepare_download_files()
    run_with_ppp("HTTPDownload", application)


if __name__ == "__main__":
    main()
