"""Regression evidence for the pre-release security audit."""
import http.client
import io
import socket
import threading
import time
import unittest
from unittest.mock import patch

from nascp import agent, server


class DownloadSecurityTests(unittest.TestCase):
    def test_rejects_non_https_and_embedded_credentials(self):
        for url in ('http://example.com/a', 'file:///etc/passwd',
                    'https://user:secret@example.com/a'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                agent.fetch(url)

    def test_redirect_cannot_downgrade_https(self):
        redirect = agent.HTTPSRedirect()
        request = agent.urllib.request.Request('https://example.com/a')
        with self.assertRaises(ValueError):
            redirect.redirect_request(request, None, 302, '', {}, 'http://example.com/a')
        self.assertEqual(redirect.redirect_request(request, None, 302, '', {},
                         'https://cdn.example.com/a').full_url, 'https://cdn.example.com/a')

    def test_download_limit_rejects_instead_of_silently_truncating(self):
        for data, accepted in ((b'1234', True), (b'12345', False)):
            with patch.object(agent, 'DOWNLOAD_LIMIT', 4), patch.object(agent.urllib.request, 'build_opener') as opener:
                opener.return_value.open.return_value = io.BytesIO(data)
                if accepted:
                    self.assertEqual(agent.fetch('https://example.com/a'), data)
                else:
                    with self.assertRaises(ValueError):
                        agent.fetch('https://example.com/a')


class IngressTests(unittest.TestCase):
    def setUp(self):
        class Handler(server.Handler):
            def handle_request(self):
                if self.command == 'POST':
                    self.read_body(int(self.headers['Content-Length']))
                if self.path == '/slow-operation':
                    time.sleep(.5)
                self.reply(200, {'ok': True})

            def log_message(self, *args):
                pass

        self.deadline = patch.object(server, 'INGRESS_TIMEOUT', .25)
        self.deadline.start()
        self.http = server.PublicHTTPServer(('127.0.0.1', 0), Handler)
        self.http.tls_enabled = False
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        self.deadline.stop()

    def test_trickling_headers_and_body_have_absolute_deadline(self):
        for prefix in (b'GET / HTTP/1.0\r\nX-Slow: ',
                       b'POST / HTTP/1.0\r\nContent-Length: 1000\r\n\r\n'):
            with self.subTest(prefix=prefix), socket.create_connection(self.http.server_address, timeout=2) as client:
                client.sendall(prefix)
                start = time.monotonic()
                disconnected = False
                while time.monotonic() - start < 1:
                    try:
                        client.sendall(b'x')
                        time.sleep(.025)
                    except OSError:
                        disconnected = True
                        break
                self.assertTrue(disconnected, 'Trickled bytes kept the request alive')
                self.assertLess(time.monotonic() - start, .9)
        connection = http.client.HTTPConnection(*self.http.server_address, timeout=2)
        connection.request('GET', '/')
        self.assertEqual(connection.getresponse().status, 200)
        connection.close()

    def test_rejects_ambiguous_request_framing(self):
        for headers in (b'Content-Length: 0\r\nContent-Length: 0',
                        b'Transfer-Encoding: chunked'):
            with socket.create_connection(self.http.server_address, timeout=2) as client:
                client.sendall(b'POST / HTTP/1.0\r\n' + headers + b'\r\n\r\n')
                self.assertIn(b' 400 ', client.recv(1024).split(b'\r\n')[0])

    def test_ingress_deadline_does_not_kill_long_operations(self):
        connection = http.client.HTTPConnection(*self.http.server_address, timeout=2)
        connection.request('GET', '/slow-operation')
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertIn(b'true', response.read())
        connection.close()
