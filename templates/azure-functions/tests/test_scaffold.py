"""Smoke tests for the scaffold the Code Factory starts from. Feature tests follow the same pattern: build the app on
the in-memory platform with LocalPlatform() and call platform.http(...), platform.drain() and platform.tick(...)."""
import unittest
from datetime import datetime, timezone

from runtime import HttpError, Registry, Response, require_fields
from runtime.local import LocalPlatform

ANA = {'id': 'u-ana', 'name': 'Ana', 'email': 'ana@example.com', 'roles': ['Submitter']}
MAX = {'id': 'u-max', 'name': 'Max', 'email': 'max@example.com', 'roles': ['Manager']}


def demo_app() -> Registry:
    """A throwaway app on its own registry, so these tests never add handlers to the real one."""
    reg = Registry()

    @reg.http('POST', 'notes')
    def create_note(req, ctx):
        require_fields(req.body, ['text'])
        note = ctx.records('notes').create({'text': req.body['text'], 'by': req.user.id})
        ctx.send('note-created', {'id': note['id']}, message_id=note['id'])
        return Response(201, note)

    @reg.http('GET', 'notes/{id}')
    def get_note(req, ctx):
        note = ctx.records('notes').get(req.params['id'])
        if not note:
            raise HttpError(404, 'Note not found')
        return note

    @reg.http('GET', 'notes', roles=['Manager'])
    def export_notes(req, ctx):
        rows = '\n'.join(f'{n["id"]},{n["text"]}' for n in ctx.records('notes').all())
        return Response(200, 'id,text\n' + rows, content_type='text/csv')

    @reg.queue('note-created', max_delivery=3)
    def announce(message, ctx):
        note = ctx.records('notes').get(message['id'])
        if note['text'] == 'boom':
            raise RuntimeError('cannot announce')
        ctx.notify('general', {'type': 'AdaptiveCard', 'body': [{'type': 'TextBlock', 'text': note['text']}]})

    @reg.timer('0 0 7 * * 1', name='weekly')
    def weekly(ctx):
        ctx.notify('general', {'text': f'{len(ctx.records("notes").all())} notes'})

    return reg


class ScaffoldTest(unittest.TestCase):
    def setUp(self):
        self.p = LocalPlatform(demo_app(), now=datetime(2026, 1, 5, 6, 0, tzinfo=timezone.utc))

    def test_health_responds_without_sign_in(self):
        res = LocalPlatform().http('GET', '/api/health')
        self.assertEqual(res.status, 200)
        self.assertEqual(res.body, {'ok': True})

    def test_unknown_route_is_404(self):
        res = self.p.http('GET', '/api/nothing-here', user=ANA)
        self.assertEqual(res.status, 404)
        self.assertIn('No route', res.body['error'])

    def test_sign_in_and_roles_are_enforced(self):
        self.assertEqual(self.p.http('POST', '/api/notes', {'text': 'x'}).status, 401)
        self.assertEqual(self.p.http('GET', '/api/notes', user=ANA).status, 403)
        self.assertEqual(self.p.http('GET', '/api/notes', user=MAX).status, 200)

    def test_missing_field_is_400_naming_it(self):
        res = self.p.http('POST', '/api/notes', {'text': '  '}, user=ANA)
        self.assertEqual(res.status, 400)
        self.assertEqual(res.body['error'], 'Missing required field: text')

    def test_create_read_and_route_params(self):
        created = self.p.http('POST', '/api/notes', {'text': 'hello'}, user=ANA)
        self.assertEqual(created.status, 201)
        got = self.p.http('GET', f'/api/notes/{created.body["id"]}', user=ANA)
        self.assertEqual(got.body['text'], 'hello')
        self.assertEqual(got.body['by'], 'u-ana')

    def test_queue_message_is_processed_by_drain(self):
        self.p.http('POST', '/api/notes', {'text': 'hello'}, user=ANA)
        self.assertEqual(self.p.cards, [])
        self.p.drain()
        self.assertEqual(len(self.p.cards), 1)
        self.assertEqual(self.p.cards[0]['to'], 'general')

    def test_redelivered_message_id_is_dropped_by_duplicate_detection(self):
        created = self.p.http('POST', '/api/notes', {'text': 'hello'}, user=ANA)
        self.p.services.send('note-created', {'id': created.body['id']}, message_id=created.body['id'])
        self.p.drain()
        self.assertEqual(len(self.p.cards), 1)

    def test_failing_message_retries_then_dead_letters_and_alerts(self):
        self.p.http('POST', '/api/notes', {'text': 'boom'}, user=ANA)
        self.assertEqual(self.p.drain(), 3)
        self.assertEqual(len(self.p.dead_letters['note-created']), 1)
        self.assertEqual(self.p.alerts[0]['message'], 'Message dead-lettered')

    def test_scheduled_message_waits_for_the_clock(self):
        reg = demo_app()
        p = LocalPlatform(reg, now=datetime(2026, 1, 5, tzinfo=timezone.utc))
        note = p.records('notes').create({'text': 'later'})
        p.services.send('note-created', {'id': note['id']}, at=datetime(2026, 1, 5, 4, tzinfo=timezone.utc))
        self.assertEqual(p.drain(), 0)
        p.advance(hours=4)
        self.assertEqual(p.drain(), 1)

    def test_timer_runs_by_name(self):
        self.p.records('notes').create({'text': 'a'})
        self.p.tick('weekly')
        self.assertEqual(self.p.cards[-1]['card'], {'text': '1 notes'})

    def test_csv_response(self):
        self.p.records('notes').create({'id': 'n1', 'text': 'a'})
        res = self.p.http('GET', '/api/notes', user=MAX)
        self.assertEqual(res.headers['content-type'], 'text/csv')
        self.assertEqual(res.text, 'id,text\nn1,a')

    def test_records_concurrency_and_conflicts(self):
        notes = self.p.records('notes')
        first = notes.create({'id': 'n1', 'text': 'a'})
        with self.assertRaises(HttpError) as dup:
            notes.create({'id': 'n1', 'text': 'b'})
        self.assertEqual(dup.exception.status, 409)
        notes.update('n1', {'text': 'b'}, etag=first['_etag'])
        with self.assertRaises(HttpError) as stale:
            notes.update('n1', {'text': 'c'}, etag=first['_etag'])
        self.assertEqual(stale.exception.status, 412)
        self.assertEqual(notes.all(text='b')[0]['id'], 'n1')

    def test_the_app_loads_its_features(self):
        names = [h.name for h in LocalPlatform().registry.handlers]
        self.assertIn('health', names)
        self.assertEqual(len(names), len(set(names)))


if __name__ == '__main__':
    unittest.main()
