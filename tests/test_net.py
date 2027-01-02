import gzip
import json
import socket
import ssl
import tempfile
import unittest
import urllib.error
from unittest import mock

from app import net


def certificate(code):
    e = ssl.SSLCertVerificationError(1, "certificate verify failed")
    e.verify_code = code
    return urllib.error.URLError(e)


class Net(unittest.TestCase):
    def test_only_the_public_internet(self):
        for url in ("https://jobs.example.com/1", "http://93.184.216.34/x"):
            self.assertTrue(net.is_public(url), url)
        for url in ("http://localhost:8787/", "http://127.0.0.1/", "http://[::1]/", "http://192.168.1.1/admin", "http://10.0.0.5", "http://169.254.169.254/latest", "http://printer.local/", "http://nas/",
                    "http://2130706433/", "http://0x7f.0.0.1/", "http://127.1/", "file:///etc/passwd", ""):
            self.assertFalse(net.is_public(url), url)
        with self.assertRaises(urllib.error.URLError):
            net.fetch("http://localhost:8787/api/all")

    def test_compressed_answers(self):
        text = "Internship in Zürich".encode("utf-8")
        self.assertEqual(net.unpack(text), text)
        self.assertEqual(net.unpack(gzip.compress(text)), text)
        self.assertEqual(net.unpack(gzip.compress(gzip.compress(text))), text)
        self.assertEqual(len(net.unpack(gzip.compress(b"a" * 5000), 1000)), 1000)  # a tiny file must not unpack into gigabytes

    def test_windows_fetches_a_missing_root_certificate_once(self):
        page = mock.MagicMock()
        page.__enter__.return_value = mock.Mock(read=lambda n: b"Internship", geturl=lambda: "https://jobs.example/1", headers=mock.Mock(get_content_charset=lambda: "utf-8"))
        before, after = mock.Mock(), mock.Mock()
        before.open.side_effect, after.open.side_effect = certificate(20), [page, certificate(20)]
        with mock.patch.object(net, "WINDOWS", True), mock.patch.object(net, "_opener", before), mock.patch.object(net, "opener", return_value=after), \
                mock.patch.dict(net._asked, clear=True), mock.patch.object(net, "_windows_looks") as looks:
            self.assertEqual(net.fetch("https://jobs.example/1", tries=1), "Internship")
            looks.assert_called_once_with("https://jobs.example/")
            with self.assertRaises(urllib.error.URLError):  # Windows does not know it either, so nothing is asked twice
                net.fetch("https://jobs.example/2", tries=3)
            self.assertEqual((looks.call_count, after.open.call_count), (1, 2))
            before.open.side_effect, net._opener = certificate(10), before  # expired: no list of certificates helps
            with self.assertRaises(urllib.error.URLError):
                net.fetch("https://old.example/", tries=3)
            self.assertEqual(looks.call_count, 1)

    def test_a_mac_without_certificates_uses_those_of_the_system(self):
        with tempfile.NamedTemporaryFile() as f, mock.patch.object(net, "WINDOWS", False), mock.patch.object(net, "ROOTS", ("/nowhere/cert.pem", f.name)):
            for cafile, capath, expected in ((None, None, f.name), ("/usr/local/cert.pem", None, "")):
                with mock.patch.object(net.ssl, "get_default_verify_paths", return_value=mock.Mock(cafile=cafile, capath=capath)):
                    self.assertEqual(net.system_roots(), expected)

    def test_says_what_went_wrong(self):
        for error, words in ((urllib.error.HTTPError("https://x.example", 404, "", {}, None), "the page does not exist"), (urllib.error.HTTPError("https://x.example", 403, "", {}, None), "the site answered 403"),
                             (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), "the address was not found, or there is no internet connection"), (certificate(20), "the site's certificate could not be checked"),
                             (socket.timeout("timed out"), "no answer in time"), (urllib.error.URLError(ConnectionResetError(10054, "reset")), "the connection broke"),
                             (urllib.error.URLError("not an address on the internet"), "not an address on the internet"), (json.JSONDecodeError("Expecting value", "<html>", 0), "the page has an unexpected form")):
            self.assertEqual(net.why(error), words)

    def test_letters_of_other_languages(self):
        self.assertEqual(net.decode("Zürich".encode("latin-1"), "latin-1"), "Zürich")
        self.assertEqual(net.decode('<meta charset="windows-1252">Köln'.encode("cp1252")), '<meta charset="windows-1252">Köln')
        self.assertEqual(net.decode("Köln".encode("utf-8"), "no-such-charset"), "Köln")

    def test_tells_text_from_a_file(self):
        self.assertTrue(net.readable("You study physics.\n\tWe build lasers – in Łódź."))
        self.assertFalse(net.readable(net.decode(gzip.compress(("You study physics. " * 200).encode()))))

    def test_letters_that_a_site_encoded_twice(self):
        twice = lambda s: s.encode("utf-8").decode("latin-1")
        self.assertEqual(net.mended(twice("Iași și București")), "Iași și București")
        self.assertEqual(net.decode(twice("Timișoara").encode("utf-8"), "utf-8"), "Timișoara")
        self.assertEqual(net.mended("Zürich, São Paulo, 20 £"), "Zürich, São Paulo, 20 £")  # real text stays as it is


if __name__ == "__main__":
    unittest.main()
