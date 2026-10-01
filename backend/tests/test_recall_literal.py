import unittest

from app.whole_mind.recall import RecallQuery, signals, rank


class LiteralTests(unittest.TestCase):
    def test_short_chinese_phrase_multiterm_and_no_semantic_claim(self):
        for term in ('雨', '小雨', '门口的小雨'):
            self.assertIsNotNone(signals(RecallQuery(terms=(term,)), 'm', '门口的小雨很安静', None))
        self.assertIsNotNone(signals(RecallQuery(terms=('门口', '安静')), 'm', '门口的小雨很安静', None))
        self.assertIsNone(signals(RecallQuery(terms=('降水',)), 'm', '门口的小雨很安静', None))
        self.assertIsNotNone(signals(RecallQuery(phrase='%_\\'), 'm', '原话%_\\结束', None))

    def test_unknown_event_time_does_not_borrow_acceptance_time(self):
        query = RecallQuery(start=10, end=20, time_field='occurred_at_ms')
        self.assertIsNone(signals(query, 'm', '记得发生过，时间未知', None))
        self.assertIsNotNone(signals(query, 'm', '确切发生时间', 15))

    def test_ambiguous_names_remain_competing_not_importance(self):
        query = RecallQuery(terms=('小林',))
        candidates = [dict(id=str(n), source=dict(id=str(n)), signals=signals(query, str(n), text, None))
                      for n, text in enumerate(('小林在公园', '小林在书店'))]
        result = rank(candidates)
        self.assertEqual(result[0]['competing'], ['1'])
        self.assertEqual(result[1]['competing'], ['0'])

    def test_closed_query_scope_and_boolean_time_rejected(self):
        for args in (dict(terms=('x',), source='candidate'), dict(terms=('x',), source='mori_evidence'),
                     dict(start=True), dict(terms=('',)), dict()):
            with self.subTest(args=args), self.assertRaises(ValueError):
                RecallQuery(**args)
