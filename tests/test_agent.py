"""Exercise the real workflow against the supplied HTTP business mock."""
import concurrent.futures
import datetime as dt
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from http.server import HTTPServer

from agent.model import extract, validate
from agent.service import Service, pricing
from app import make_server
from mock import business_api

ROOT = Path(__file__).resolve().parents[1]


class AgentTests(unittest.TestCase):
    def setUp(self):
        business_api.STATE.update(down=False, fail_first=0, seen=0)
        self.temp = tempfile.TemporaryDirectory()
        self.mock = HTTPServer(('127.0.0.1', 0), business_api.H)
        self.thread = threading.Thread(target=self.mock.serve_forever, daemon=True)
        self.thread.start()
        self.db = Path(self.temp.name) / 'test.sqlite3'
        self.api = f'http://127.0.0.1:{self.mock.server_port}'
        self.service = Service(self.db, self.api, today=lambda: dt.date(2026, 12, 1))
        self.scenarios = json.loads((ROOT / 'data/scenarios.json').read_text(encoding='utf-8'))

    def tearDown(self):
        self.mock.shutdown()
        self.mock.server_close()
        self.thread.join()
        self.temp.cleanup()

    def test_success_and_restart(self):
        result = self.service.handle(self.scenarios[0])
        self.assertEqual(result['quote']['total'], 17013)
        self.assertEqual(result['quote']['end'], '2026-12-12')
        self.assertEqual(result, Service(self.db, self.api, today=self.service.today).handle(self.scenarios[0]))
        self.assertEqual(len(self.service.dashboard()['quotes']), 1)

    def test_past_date_rejected_before_business_api(self):
        self.service.today = lambda: dt.date(2026, 12, 16)
        with patch.object(self.service, 'api_get') as api:
            response = self.service.handle(self.scenarios[0])
        self.assertEqual(response['status'], 'invalid_request')
        self.assertEqual(response['reason'], 'past_date')
        self.assertIn('2026-12-16', response['reply'])
        self.assertNotIn('quote', response)
        self.assertEqual(self.service.dashboard()['quotes'], [])
        api.assert_not_called()

    def test_today_and_future_start_dates_are_allowed(self):
        for today in (dt.date(2026, 12, 10), dt.date(2026, 12, 9)):
            with self.subTest(today=today):
                self.service.today = lambda: today
                response = self.service.handle(dict(self.scenarios[0], event_id=str(today)))
                self.assertEqual(response['status'], 'sent')

    def test_past_date_in_incomplete_message_can_be_corrected(self):
        self.service.today = lambda: dt.date(2026, 12, 16)
        event = dict(self.scenarios[0], text='I need 2 excavators starting 2026-12-10', event_id='past-partial')
        self.assertEqual(self.service.handle(event)['reason'], 'past_date')
        response = self.service.handle(dict(event, text='starting 2026-12-23 for 3 days', event_id='corrected'))
        self.assertEqual(response['quote']['qty'], 2)
        self.assertEqual(response['quote']['start'], '2026-12-23')

    def test_past_date_from_saved_draft_is_rejected(self):
        event = dict(self.scenarios[0], text='I need 1 excavator starting 2026-12-10', event_id='draft')
        self.assertEqual(self.service.handle(event)['status'], 'needs_details')
        self.service.today = lambda: dt.date(2026, 12, 11)
        with patch.object(self.service, 'api_get') as api:
            response = self.service.handle(dict(event, text='for 3 days', event_id='next-day'))
        self.assertEqual(response['reason'], 'past_date')
        api.assert_not_called()

    def test_staff_cannot_approve_rental_that_has_already_started(self):
        response = self.service.handle(self.scenarios[2])
        self.service.today = lambda: dt.date(2026, 12, 15)
        with self.assertRaisesRegex(ValueError, 'past'):
            self.service.decide(response['quote_id'], 'approve')
        self.assertEqual(self.service.dashboard()['quotes'][0]['status'], 'pending')
        self.service.decide(response['quote_id'], 'reject')

    def test_duplicate_concurrent_webhooks(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            replies = list(pool.map(self.service.handle, [self.scenarios[2]] * 5))
        self.assertTrue(all(reply == replies[0] for reply in replies))
        dashboard = self.service.dashboard()
        self.assertEqual(len(dashboard['quotes']), 1)
        self.assertEqual(sum(a['action'] == 'approval_requested' for a in dashboard['audit']), 1)

    def test_api_down_no_quote(self):
        business_api.STATE['down'] = True
        response = self.service.handle(self.scenarios[0])
        self.assertEqual(response['status'], 'service_unavailable')
        self.assertEqual(self.service.dashboard()['quotes'], [])
        self.assertEqual(business_api.STATE['seen'], 3)

    def test_all_supplied_scenarios(self):
        for scenario in self.scenarios:
            with self.subTest(scenario=scenario['scenario']):
                response = self.service.handle(scenario)
                expected = scenario['expect']
                if expected['total'] is not None:
                    quote = next(q for q in self.service.dashboard()['quotes'] if q['id'] == response['quote_id'])
                    self.assertEqual(quote['total'], expected['total'])
                    self.assertEqual(quote['needs_approval'], expected['needs_approval'])
                elif expected['available'] is False:
                    self.assertEqual(response['status'], 'unavailable')
                else:
                    self.assertEqual(response['status'], 'needs_details')

    def test_approval_is_private_and_durable(self):
        result = self.service.handle(self.scenarios[2])
        self.assertNotIn('quote', result)
        self.assertNotIn('52430', result['reply'])
        cid = self.scenarios[2]['conversation_id']
        self.assertNotIn('total', self.service.customer_quotes(cid)[0])
        self.service.decide(result['quote_id'], 'approve')
        restarted = Service(self.db, self.api, today=self.service.today)
        self.assertEqual(restarted.customer_quotes(cid)[0]['total'], 52430)
        self.assertEqual(restarted.customer_quotes(cid)[0]['status'], 'sent')
        with self.assertRaises(ValueError):
            self.service.decide(result['quote_id'], 'approve')

    def test_rejection_hides_quote(self):
        result = self.service.handle(self.scenarios[2])
        self.service.decide(result['quote_id'], 'reject')
        quote = self.service.customer_quotes(self.scenarios[2]['conversation_id'])[0]
        self.assertEqual(quote['status'], 'rejected')
        self.assertNotIn('total', quote)

    def test_boundaries_and_validation(self):
        self.assertEqual(pricing(4800, 1, 7)['discount'], 3360)
        self.assertFalse(pricing(1, 1, 30)['needs_approval'])
        self.assertTrue(pricing(1, 1, 31)['needs_approval'])
        self.assertFalse(pricing(45229, 1, 1)['needs_approval'])  # 50000 after VAT
        self.assertTrue(pricing(45230, 1, 1)['needs_approval'])
        for details in [dict(type='crane', qty=-1), dict(type='forklift', qty=True),
                        dict(type='crane', qty=1, start='2026-12-14', days=0),
                        dict(type='crane', qty=1, start='2026-12-14', end='2026-12-13')]:
            with self.assertRaises(ValueError):
                validate(details)
        self.assertEqual(extract('I need 2 forklifts starting 2026-12-14 for 10 days')['qty'], 2)

    def test_follow_up_details(self):
        self.service.handle(self.scenarios[5])
        event = dict(self.scenarios[5], event_id='followup', text='เริ่ม 2026-12-14 5 วัน')
        self.assertEqual(self.service.handle(event)['status'], 'pending')

    def test_follow_up_preserves_quantity(self):
        first = dict(self.scenarios[5], text='I need 2 cranes', event_id='partial')
        self.service.handle(first)
        result = self.service.handle(dict(first, event_id='more-details', text='starting 2026-12-14 for 5 days'))
        quote = self.service.dashboard()['quotes'][0]
        self.assertEqual(result['status'], 'pending')
        self.assertEqual(quote['qty'], 2)

    def test_ollama_adapter_and_failure(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self):
                return json.dumps({'message': {'content': json.dumps({
                    'type': 'forklift', 'qty': 2, 'start': '2026-12-14', 'days': 10,
                })}}).encode()

        with patch('agent.model.urllib.request.urlopen', return_value=Response()) as mocked:
            parsed = extract('Two forklifts please', provider='ollama')
            self.assertEqual(parsed['end'], '2026-12-23')
            body = json.loads(mocked.call_args.args[0].data)
            self.assertEqual(body['model'], 'gemma4:e2b')
            self.assertEqual(body['format'], 'json')
        self.service.provider = 'ollama'
        with patch('agent.model.urllib.request.urlopen', side_effect=OSError('Offline')):
            self.assertEqual(self.service.handle(self.scenarios[0])['status'], 'service_unavailable')
        self.assertEqual(self.service.dashboard()['quotes'], [])

    def test_http_staff_auth_and_static_ui(self):
        server = make_server(self.service, 'test-secret', 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with urllib.request.urlopen(base) as response:
                self.assertIn(b'Rental assistant', response.read())
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + '/api/dashboard')
            self.assertEqual(error.exception.code, 401)
            request = urllib.request.Request(base + '/api/dashboard', headers={'Authorization': 'Bearer test-secret'})
            with urllib.request.urlopen(request) as response:
                self.assertEqual(json.load(response)['requests'], 0)
            request = urllib.request.Request(base + '/api/decision', b'{"quote_id":"x","decision":"approve"}', {'Content-Type': 'application/json'})
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request)
            self.assertEqual(error.exception.code, 401)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
