"""Grounded reply generation, including a real HTTP Ollama-protocol fixture."""
import json
import datetime as dt
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from agent.replies import generate_reply
from agent.service import Service
from mock import business_api
from mock.stub_model import extract


class Response:
    def __init__(self, content):
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, *args):
        return json.dumps({'message': {'content': json.dumps(self.content)}}).encode()


class ReplyTests(unittest.TestCase):
    def test_generated_reply_keeps_verified_outcome(self):
        result = {'status': 'sent', 'reply': 'Your total is ฿17,013. No equipment is reserved.'}
        with patch('agent.replies.urllib.request.urlopen', return_value=Response({
                'reply': 'Thanks for sharing your plans! {{outcome}} Happy to help with your next project.'})) as call:
            reply = generate_reply(result)
        self.assertIn(result['reply'], reply['reply'])
        self.assertEqual(reply['reply_source'], 'ollama')
        self.assertEqual(reply['reply_model'], 'gemma4:e2b')
        request = json.loads(call.call_args.args[0].data)
        self.assertEqual(request['model'], 'gemma4:e2b')
        self.assertEqual(call.call_args.kwargs['timeout'], 20)

    def test_unsafe_or_malformed_drafts_fall_back(self):
        result = {'status': 'pending', 'reply': 'Your request is waiting for staff review.'}
        for draft in [
                'Approved! {{outcome}}', 'The price is 100 baht. {{outcome}}',
                'Equipment is available. {{outcome}}', 'Your booking is confirmed. {{outcome}}',
                'อนุมัติแล้ว {{outcome}}', 'Thanks {{outcome}} {{outcome}}',
                'Hello!', '{{outcome}}', '{{outcome}} https://example.com',
                '<script>{{outcome}}</script>', '{{outcome}} {{secret}}', None, 42]:
            with self.subTest(draft=draft), patch('agent.replies.urllib.request.urlopen', return_value=Response({'reply': draft})):
                reply = generate_reply(result)
                self.assertEqual(reply['reply'], result['reply'])
                self.assertEqual(reply['reply_source'], 'fallback')

    def test_network_failure_falls_back(self):
        with patch('agent.replies.urllib.request.urlopen', side_effect=TimeoutError):
            reply = generate_reply({'status': 'sent', 'reply': 'Verified result'})
        self.assertEqual(reply['reply'], 'Verified result')
        self.assertEqual(reply['reply_source'], 'fallback')


class OllamaWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.fail_generation = False
        owner = self

        class Ollama(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                owner.requests.append(payload)
                if payload['messages'][0]['content'].startswith('Extract'):
                    output = extract(payload['messages'][1]['content'])
                else:
                    output = {'reply': 'Thanks for sharing your plans! {{outcome}} Let me know how else I can help.'}
                    if owner.fail_generation:
                        self.send_error(503)
                        return
                body = json.dumps({'message': {'content': json.dumps(output)}}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        business_api.STATE.update(down=False, fail_first=0, seen=0)
        self.temp = tempfile.TemporaryDirectory()
        self.servers = [HTTPServer(('127.0.0.1', 0), business_api.H),
                        HTTPServer(('127.0.0.1', 0), Ollama)]
        self.threads = []
        for server in self.servers:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.threads.append(thread)
        self.db = Path(self.temp.name) / 'reply-tests.sqlite3'
        self.api = f'http://127.0.0.1:{self.servers[0].server_port}'
        self.ollama_url = f'http://127.0.0.1:{self.servers[1].server_port}'
        self.service = Service(self.db, self.api, 'ollama', ollama_url=self.ollama_url, today=lambda: dt.date(2026, 12, 1))

    def tearDown(self):
        for server, thread in zip(self.servers, self.threads):
            server.shutdown()
            server.server_close()
            thread.join()
        self.temp.cleanup()

    @staticmethod
    def event(text, eid='event'):
        return {'event_id': eid, 'conversation_id': 'conversation', 'text': text,
                'sender': {'name': 'PRIVATE NAME', 'phone': 'PRIVATE PHONE'}}

    def test_http_generation_persistence_and_duplicate(self):
        event = self.event('ขอเช่ารถขุด 1 คัน เริ่ม 2026-12-10 3 วัน')
        response = self.service.handle(event)
        self.assertEqual(response['reply_source'], 'ollama')
        self.assertIn('17,013', response['reply'])
        self.assertEqual(len(self.requests), 2)  # extraction, then reply
        restarted = Service(self.db, self.api, 'ollama', ollama_url=self.ollama_url, today=self.service.today)
        self.assertEqual(restarted.handle(event), response)
        self.assertEqual(len(self.requests), 2)
        quote = restarted.customer_quotes('conversation')[0]
        self.assertEqual(quote['reply'], response['reply'])
        self.assertNotIn('PRIVATE', json.dumps(self.requests))

    def test_pending_private_then_approved_generated_message(self):
        event = self.event('ขอราคารถเครน 1 คัน เริ่ม 2026-12-14 5 วัน')
        response = self.service.handle(event)
        self.assertEqual(response['status'], 'pending')
        self.assertEqual(response['reply_source'], 'ollama')
        generation_payload = json.dumps(self.requests[-1])
        self.assertNotIn('52430', generation_payload)
        self.assertNotIn('52,430', generation_payload)
        self.assertNotIn('quote', response)
        self.assertNotIn('total', self.service.customer_quotes('conversation')[0])
        self.service.decide(response['quote_id'], 'approve')
        quote = self.service.customer_quotes('conversation')[0]
        self.assertEqual(quote['reply_source'], 'ollama')
        self.assertEqual(quote['status'], 'sent')
        self.assertIn('52,430', quote['reply'])
        self.assertEqual(len(self.requests), 3)
        self.service.customer_quotes('conversation')
        self.assertEqual(len(self.requests), 3)  # polling never calls the model

    def test_rejection_has_generated_reply_without_amount(self):
        response = self.service.handle(self.event('ขอราคารถเครน 1 คัน เริ่ม 2026-12-14 5 วัน'))
        self.service.decide(response['quote_id'], 'reject')
        quote = self.service.customer_quotes('conversation')[0]
        self.assertEqual(quote['reply_source'], 'ollama')
        self.assertEqual(quote['status'], 'rejected')
        self.assertNotIn('total', quote)
        self.assertNotIn('52430', json.dumps(self.requests[-1]))

    def test_reply_failure_does_not_lose_or_duplicate_quote(self):
        self.fail_generation = True
        event = self.event('ขอเช่ารถขุด 1 คัน เริ่ม 2026-12-10 3 วัน')
        response = self.service.handle(event)
        self.assertEqual(response['status'], 'sent')
        self.assertEqual(response['quote']['total'], 17013)
        self.assertEqual(response['reply_source'], 'fallback')
        self.assertEqual(self.service.handle(event), response)
        self.assertEqual(len(self.service.dashboard()['quotes']), 1)
        self.assertTrue(any(a['action'] == 'reply_fallback' for a in self.service.dashboard()['audit']))

    def test_outage_and_missing_details_get_grounded_replies(self):
        response = self.service.handle(self.event('อยากเช่ารถเครนค่ะ'))
        self.assertEqual(response['status'], 'needs_details')
        self.assertEqual(response['reply_source'], 'ollama')
        business_api.STATE['down'] = True
        response = self.service.handle(self.event('ขอเช่ารถขุด 1 คัน เริ่ม 2026-12-10 3 วัน', 'outage'))
        self.assertEqual(response['status'], 'service_unavailable')
        self.assertEqual(response['reply_source'], 'ollama')
        self.assertIn('No quotation has been issued', response['reply'])
        self.assertEqual(self.service.dashboard()['quotes'], [])


if __name__ == '__main__':
    unittest.main()
